"""Load and validate repair records."""

import csv
import logging
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from enum import Enum
from pathlib import Path
from typing import Protocol

logger = logging.getLogger(__name__)

REQUIRED_COLUMNS = (
    "id",
    "data_provider",
    "country",
    "partner_product_category",
    "product_category",
    "product_category_id",
    "brand",
    "year_of_manufacture",
    "product_age",
    "repair_status",
    "repair_barrier_if_end_of_life",
    "group_identifier",
    "event_date",
    "problem",
)

# date.fromisoformat also accepts forms such as 20240315, so the shape is checked separately.
_DATE_SHAPE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class DataError(Exception):
    """The file cannot be used at all."""


class RepairStatus(Enum):
    FIXED = "Fixed"
    REPAIRABLE = "Repairable"
    END_OF_LIFE = "End of life"
    UNKNOWN = "Unknown"


@dataclass(frozen=True)
class RepairRecord:
    id: str
    product_category: str
    status: RepairStatus
    problem: str


@dataclass(frozen=True)
class LoadResult:
    records: tuple[RepairRecord, ...]
    rejected: int


@dataclass(frozen=True)
class _Row:
    line: int
    fields: list[str]


class _CsvReader(Protocol):
    """The parts of csv.reader used here. The csv module has no public name for its type."""

    line_num: int

    def __iter__(self) -> Iterator[list[str]]: ...


class _RejectedRow(Exception):
    """The message is the reason. It must never include anything from the row."""


def load_records(path: Path) -> LoadResult:
    try:
        # utf-8-sig reads files both with and without a byte-order mark.
        with path.open(encoding="utf-8-sig", newline="") as handle:
            # Without strict, an unclosed quote silently swallows every row after it.
            reader = csv.reader(handle, strict=True)
            try:
                return _parse(_rows(reader), path.name)
            except csv.Error as error:
                raise DataError(f"{path.name} is not readable CSV (line {reader.line_num})") from error
    except FileNotFoundError as error:
        raise DataError(f"file not found: {path.name}") from error
    except OSError as error:
        # str(error) would show the full path; strerror is only the reason.
        reason = f": {error.strerror}" if error.strerror else ""
        raise DataError(f"cannot read {path.name}{reason}") from error
    except UnicodeDecodeError as error:
        raise DataError(f"{path.name} is not valid UTF-8") from error


def _rows(reader: _CsvReader) -> Iterator[_Row]:
    """Yield non-blank rows with the line each one starts on, as a quoted field can span lines."""
    previous_end = 0
    for fields in reader:
        start, previous_end = previous_end + 1, reader.line_num
        if fields:
            yield _Row(start, fields)


def _parse(rows: Iterator[_Row], file_name: str) -> LoadResult:
    header = next(rows, None)
    columns = [] if header is None else header.fields
    _check_columns(columns, file_name)
    records: list[RepairRecord] = []
    used_ids: set[str] = set()
    rejected = 0
    for row in rows:
        try:
            record = _to_record(columns, row.fields, used_ids)
        except _RejectedRow as reason:
            logger.warning("line %d: %s", row.line, reason)
            rejected += 1
        else:
            used_ids.add(record.id)
            records.append(record)
    if rejected:
        logger.warning("rows rejected in total: %d", rejected)
    return LoadResult(tuple(records), rejected)


def _check_columns(columns: list[str], file_name: str) -> None:
    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        raise DataError(f"{file_name}: missing columns: {', '.join(missing)}")
    repeated = [name or "(blank)" for name, count in Counter(columns).items() if count > 1]
    if repeated:
        raise DataError(f"{file_name}: repeated column names: {', '.join(repeated)}")


def _to_record(columns: list[str], fields: list[str], used_ids: set[str]) -> RepairRecord:
    if len(fields) != len(columns):
        raise _RejectedRow("wrong number of fields")
    values = dict(zip(columns, fields, strict=True))
    if not values["id"].strip():
        raise _RejectedRow("empty id")
    if not values["product_category"].strip():
        raise _RejectedRow("empty product_category")
    if values["id"] in used_ids:
        raise _RejectedRow("duplicate id")
    status = _to_status(values["repair_status"])
    _check_date(values["event_date"])
    return RepairRecord(values["id"], values["product_category"], status, values["problem"])


def _to_status(text: str) -> RepairStatus:
    try:
        return RepairStatus(text)
    except ValueError:
        # "from None" keeps the row's contents out of any traceback.
        raise _RejectedRow("unknown repair_status") from None


def _check_date(text: str) -> None:
    if not _DATE_SHAPE.fullmatch(text):
        raise _RejectedRow("event_date is not YYYY-MM-DD")
    try:
        date.fromisoformat(text)
    except ValueError:
        raise _RejectedRow("event_date is not a real date") from None
