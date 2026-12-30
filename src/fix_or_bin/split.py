"""Check a downloaded file and split it by date, proving that no record was lost.

Nothing here may log or report what a row contains, and held-back rows are only ever counted.
"""

import csv
import hashlib
import re
from collections import Counter
from collections.abc import Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from fix_or_bin.config import COUNTRY, HELD_BACK_FROM, ITEMS, Source
from fix_or_bin.loader import DataError, RejectedRow, Row, RowValidator, read_rows

# The publisher's schema: lowercase letters, a hyphen, digits.
_ID = r"[a-z]+-[0-9]+"
_RECORD_START = rf'(?:{_ID}|"{_ID}"),'
_LINE_START = re.compile(_RECORD_START.encode("ascii"))
_INSIDE_FIELD = re.compile(rf"[\r\n]{_RECORD_START}")
_MAX_REJECTED_PERCENT = 1


class PrepareError(Exception):
    """The data cannot be prepared. The message is safe to show."""


@dataclass(frozen=True)
class SplitReport:
    kept: int
    held_back: int
    rejected: Counter[str]
    kept_uk: Counter[str]


def split_source(download: Path, source: Source, older: Path, held_back: Path) -> SplitReport:
    """Write the two parts of the download, or raise PrepareError. The caller removes unfinished files."""
    _check_fingerprint(download, source)
    if count_record_starts(download) != source.records:
        raise PrepareError(
            "The count of records in the downloaded file does not match the published count. "
            "Nothing was saved; report this to the developers."
        )
    try:
        # Closed even after a failure: Windows cannot delete a download that is still open.
        with closing(read_rows(download)) as rows:
            report = _write_parts(rows, download.name, older, held_back)
    except DataError as error:
        raise PrepareError(
            "The downloaded file cannot be read as repair records: it must be UTF-8 CSV with the expected "
            "columns. Nothing was saved; report this to the developers."
        ) from error
    _check_report(report, source)
    return report


def count_record_starts(path: Path) -> int:
    """Count lines that start with a record id, without the CSV reader, to check what that reader finds."""
    with path.open("rb") as handle:
        return sum(1 for line in handle if _LINE_START.match(line))


def count_rows(path: Path) -> int:
    """Rows after the header, used to read an output file back."""
    return sum(1 for _ in read_rows(path)) - 1


def _check_fingerprint(download: Path, source: Source) -> None:
    with download.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    if download.stat().st_size != source.size or digest != source.sha256:
        raise PrepareError(
            "The downloaded file's size or fingerprint is wrong, so it is incomplete or has changed. "
            "Nothing was saved; run the command again."
        )


def _write_parts(rows: Iterator[Row], file_name: str, older: Path, held_back: Path) -> SplitReport:
    """One row at a time, so the whole file is never held in memory."""
    header = next(rows, None)
    columns = [] if header is None else header.fields
    validator = RowValidator(columns, file_name)
    used_ids: set[str] = set()
    rejected: Counter[str] = Counter()
    kept_uk: Counter[str] = Counter()
    kept = held = 0
    with (
        older.open("w", encoding="utf-8", newline="") as older_handle,
        held_back.open("w", encoding="utf-8", newline="") as held_handle,
    ):
        older_writer, held_writer = csv.writer(older_handle), csv.writer(held_handle)
        older_writer.writerow(columns)
        held_writer.writerow(columns)
        for row in rows:
            _check_not_merged(row.fields)
            try:
                record = validator.to_record(row.fields, used_ids)
            except RejectedRow as reason:
                rejected[str(reason)] += 1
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


def _check_not_merged(fields: list[str]) -> None:
    if any(_INSIDE_FIELD.search(field) for field in fields):
        raise PrepareError(
            "Some records appear to be merged: a field contains the start of another record. "
            "Nothing was saved; report this to the developers."
        )


def _check_report(report: SplitReport, source: Source) -> None:
    rejected = sum(report.rejected.values())
    if report.kept + report.held_back + rejected != source.records:
        raise PrepareError(
            "The kept, held-back and rejected records do not add up to the published count. "
            "Nothing was saved; report this to the developers."
        )
    if rejected * 100 > source.records * _MAX_REJECTED_PERCENT:
        reasons = "; ".join(f"{reason}: {count}" for reason, count in report.rejected.most_common())
        raise PrepareError(
            f"More than {_MAX_REJECTED_PERCENT}% of rows were rejected ({reasons}). "
            "Nothing was saved; report this to the developers."
        )
    for item in ITEMS:
        if not report.kept_uk[item.category]:
            raise PrepareError(
                f"There are no UK records for {item.name} among the older records, so its name may not match "
                "the data. Nothing was saved; report this to the developers."
            )
