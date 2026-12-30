"""Check a downloaded file and split it by date, proving that no record was lost.

Nothing here may log or report what a row contains, and held-back rows are only ever counted.
The one exception is the shape of older records' ids, given when the record count is wrong.
"""

import csv
import hashlib
import json
import re
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from itertools import groupby
from pathlib import Path

from fix_or_bin.config import COUNTRY, HELD_BACK_FROM, ITEMS, Source
from fix_or_bin.loader import DataError, RejectedRow, Row, RowValidator, read_rows

# The id format is not documented. The last joiner keeps error codes such as "E18," out.
# Each repeat must start with a joiner, so a failed match cannot backtrack badly.
_ID = r"[A-Za-z]+(?:[-_][A-Za-z]+)*[-_][0-9]+"
_RECORD_START = rf'(?:{_ID}|"{_ID}"),'
_LINE_START = re.compile(_RECORD_START.encode("ascii"))
_INSIDE_FIELD = re.compile(rf"[\r\n]{_RECORD_START}")
_MAX_REJECTED_PERCENT = 1
_DATE_SHAPE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_SHAPE_PUNCTUATION = "-_.:/ "
_SHAPE_LENGTH = 20
_SHAPES_SHOWN = 10


class PrepareError(Exception):
    """The data cannot be prepared. The message is safe to show."""


@dataclass(frozen=True)
class Outputs:
    """The five files of one run. They are published in this order, so the project's two come last."""

    held_back: Path
    held_back_meta: Path
    rejected: Path
    older: Path
    older_meta: Path


@dataclass(frozen=True)
class SplitReport:
    kept: int
    held_back: int
    rejected: Counter[str]
    kept_uk: Counter[str]


def split_source(download: Path, source: Source, outputs: Outputs) -> SplitReport:
    """Write and read back every output, or raise PrepareError. The caller removes unfinished files."""
    _check_fingerprint(download, source)
    found = count_record_starts(download)
    if found != source.records:
        raise PrepareError(
            f"The record count of the downloaded file is wrong: expected {source.records}, found {found}. "
            f"Nothing was saved; report this to the developers. {_diagnose_ids(download)}"
        )
    try:
        # Closed even after a failure: Windows cannot delete a download that is still open.
        with closing(read_rows(download)) as rows:
            report = _write_parts(rows, download.name, outputs)
    except DataError as error:
        raise PrepareError(
            "The downloaded file cannot be read as repair records: it must be UTF-8 CSV with the expected "
            "columns. Nothing was saved; report this to the developers."
        ) from error
    _check_report(report, source)
    try:
        _read_back_and_describe(outputs, report, source)
    except (DataError, OSError, ValueError):
        # "from None" because these errors can show where the held-back folder is.
        raise PrepareError(
            "Could not write or read back the output files. Check free space and permissions, then run again."
        ) from None
    return report


def count_record_starts(path: Path) -> int:
    """Count lines that start with a record id, without the CSV reader, to check what that reader finds."""
    with path.open("rb") as handle:
        return sum(1 for line in handle if _LINE_START.match(line))


def _diagnose_ids(path: Path) -> str:
    """Describe the ids without showing any, so that the user can safely paste the message in public."""
    total = 0
    shapes: Counter[str] = Counter()
    try:
        with closing(read_rows(path)) as rows:
            header = next(rows, None)
            columns = [] if header is None else header.fields
            found = "id" in columns and "event_date" in columns
            for row in rows:
                total += 1
                # A row of the wrong width is skipped, as its fields may have moved or hold parts of other rows.
                if found and len(row.fields) == len(columns) and _is_older(row.fields[columns.index("event_date")]):
                    shapes[_shape(row.fields[columns.index("id")])] += 1
    except DataError:
        return "The file could not be read as CSV, so there are no id shapes."
    ids = _describe_ids(columns.index("id"), shapes) if found else "There is no id or event_date column."
    return f"{ids} The CSV reader found {total} records."


def _describe_ids(position: int, shapes: Counter[str]) -> str:
    if not shapes:
        return f"The id column is number {position + 1}. No older records were found, so there are no id shapes."
    common = ", ".join(f'"{shape}" ({count})' for shape, count in shapes.most_common(_SHAPES_SHOWN))
    return f"The id column is number {position + 1}. Common id shapes: {common}."


def _is_older(text: str) -> bool:
    """Only a real date before the split counts. Anything doubtful is treated as held back."""
    if not _DATE_SHAPE.fullmatch(text):
        return False
    try:
        return date.fromisoformat(text) < HELD_BACK_FROM
    except ValueError:
        return False


def _shape(text: str) -> str:
    """For example "xy_12" becomes "a_9". Letters of any alphabet and all digits are hidden."""
    kinds = (
        "a" if char.isalpha() else "9" if char.isdigit() else char if char in _SHAPE_PUNCTUATION else "?"
        for char in text
    )
    joined = (kind if kind in "a9" else "".join(run) for kind, run in groupby(kinds))
    return "".join(joined)[:_SHAPE_LENGTH]


def _check_fingerprint(download: Path, source: Source) -> None:
    if download.stat().st_size != source.size or _sha256(download) != source.sha256:
        raise PrepareError(
            "The downloaded file's size or fingerprint is wrong, so it is incomplete or has changed. "
            "Nothing was saved; run the command again."
        )


def _write_parts(rows: Iterator[Row], file_name: str, outputs: Outputs) -> SplitReport:
    """One row at a time, so the whole file is never held in memory."""
    header = next(rows, None)
    columns = [] if header is None else header.fields
    validator = RowValidator(columns, file_name)
    used_ids: set[str] = set()
    rejected: Counter[str] = Counter()
    kept_uk: Counter[str] = Counter()
    kept = held = 0
    with (
        outputs.older.open("w", encoding="utf-8", newline="") as older_handle,
        outputs.held_back.open("w", encoding="utf-8", newline="") as held_handle,
        outputs.rejected.open("w", encoding="utf-8", newline="") as rejected_handle,
    ):
        older_writer, held_writer = csv.writer(older_handle), csv.writer(held_handle)
        rejected_writer = csv.writer(rejected_handle)
        for writer in (older_writer, held_writer, rejected_writer):
            writer.writerow(columns)
        for row in rows:
            _check_not_merged(row.fields)
            try:
                record = validator.to_record(row.fields, used_ids)
            except RejectedRow as why:
                rejected[str(why)] += 1
                rejected_writer.writerow(row.fields)
                continue
            used_ids.add(record.id)
            if record.event_date >= HELD_BACK_FROM:
                held_writer.writerow(row.fields)
                held += 1
            else:
                older_writer.writerow(row.fields)
                kept += 1
                if record.country == COUNTRY:
                    kept_uk[record.product_category] += 1
    return SplitReport(kept, held, rejected, kept_uk)


def _read_back_and_describe(outputs: Outputs, report: SplitReport, source: Source) -> None:
    """Count what is really in each file, then write the companions that describe them."""
    written = (
        (outputs.older, report.kept),
        (outputs.held_back, report.held_back),
        (outputs.rejected, sum(report.rejected.values())),
    )
    for path, expected in written:
        if _count_rows(path) != expected:
            raise ValueError("wrong number of rows")
    common = {"source_sha256": source.sha256, "held_back_from": HELD_BACK_FROM.isoformat()}
    older = {"records": report.kept, **common, "sha256": _sha256(outputs.older), "rejected": dict(report.rejected)}
    held_back = {"records": report.held_back, **common, "sha256": _sha256(outputs.held_back)}
    for path, meta in ((outputs.older_meta, older), (outputs.held_back_meta, held_back)):
        path.write_text(json.dumps(meta), encoding="utf-8")
        if json.loads(path.read_text(encoding="utf-8")) != meta:
            raise ValueError("wrong companion")


def _count_rows(path: Path) -> int:
    """Rows after the header."""
    return sum(1 for _ in read_rows(path)) - 1


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _check_not_merged(fields: list[str]) -> None:
    if any(_INSIDE_FIELD.search(field) for field in fields):
        raise PrepareError(
            "Some records appear to be merged: a field contains the start of another record. "
            "Nothing was saved; report this to the developers."
        )


def _check_report(report: SplitReport, source: Source) -> None:
    rejected = sum(report.rejected.values())
    total = report.kept + report.held_back + rejected
    if total != source.records:
        raise PrepareError(
            f"The kept, held-back and rejected records do not add up: expected {source.records}, found {total}. "
            "Nothing was saved; report this to the developers."
        )
    if rejected * 100 > source.records * _MAX_REJECTED_PERCENT:
        reasons = "; ".join(f"{why}: {count}" for why, count in report.rejected.most_common())
        raise PrepareError(
            f"More than {_MAX_REJECTED_PERCENT}% of rows were rejected ({reasons}). "
            "Nothing was saved; report this to the developers."
        )
    missing = [item.name for item in ITEMS if not report.kept_uk[item.category]]
    if missing:
        raise PrepareError(
            f"There are no UK records among the older records for: {', '.join(missing)}. The names may not match "
            "the data. Nothing was saved; report this to the developers."
        )
