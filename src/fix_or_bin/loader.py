"""Load and validate repair records."""

import csv
import logging
import re
from collections import Counter
from collections.abc import Generator, Iterator
from contextlib import closing
from dataclasses import dataclass
from datetime import date
from enum import Enum
from operator import itemgetter
from pathlib import Path
from typing import NamedTuple, Protocol

from fix_or_bin.config import CSV_FIELD_LIMIT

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


# A dictionary lookup is much quicker than RepairStatus(text), and it runs for every row.
_STATUSES = {status.value: status for status in RepairStatus}


# Slots make the hundreds of thousands of records in the real file quicker to build.
@dataclass(frozen=True, slots=True)
class RepairRecord:
    id: str
    product_category: str
    status: RepairStatus
    problem: str
    country: str
    event_date: date


@dataclass(frozen=True)
class LoadResult:
    records: tuple[RepairRecord, ...]
    rejected: int


class Row(NamedTuple):
    line: int
    fields: list[str]


class _CsvReader(Protocol):
    """The parts of csv.reader used here. The csv module has no public name for its type."""

    line_num: int

    def __iter__(self) -> Iterator[list[str]]: ...


class RejectedRow(Exception):
    """The message is the reason. It must never include anything from the row."""


def load_records(path: Path) -> LoadResult:
    # Closed here, because Windows cannot delete or rename a file that is still open.
    with closing(read_rows(path)) as rows:
        return _load(rows, path.name)


def _load(rows: Iterator[Row], file_name: str) -> LoadResult:
    header = next(rows, None)
    validator = RowValidator([] if header is None else header.fields, file_name)
    records: list[RepairRecord] = []
    used_ids: set[str] = set()
    rejected = 0
    for row in rows:
        try:
            record = validator.to_record(row.fields, used_ids)
        except RejectedRow as reason:
            logger.warning("line %d: %s", row.line, reason)
            rejected += 1
        else:
            used_ids.add(record.id)
            records.append(record)
    if rejected:
        logger.warning("rows rejected in total: %d", rejected)
    return LoadResult(tuple(records), rejected)


def read_rows(path: Path) -> Generator[Row, None, None]:
    """Yield the non-blank rows one at a time, the header first. A file that cannot be read is a DataError."""
    csv.field_size_limit(CSV_FIELD_LIMIT)
    try:
        # utf-8-sig reads files both with and without a byte-order mark.
        with path.open(encoding="utf-8-sig", newline="") as handle:
            # Without strict, an unclosed quote silently swallows every row after it.
            reader = csv.reader(handle, strict=True)
            try:
                yield from _numbered(reader)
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


def _numbered(reader: _CsvReader) -> Iterator[Row]:
    """Give each row the line it starts on, as a quoted field can span lines."""
    previous_end = 0
    for fields in reader:
        start, previous_end = previous_end + 1, reader.line_num
        if fields:
            yield Row(start, fields)


class RowValidator:
    """Turns the fields of one row into a record. The columns are looked up once, not for every row."""

    def __init__(self, columns: list[str], file_name: str) -> None:
        _check_columns(columns, file_name)
        self._width = len(columns)
        names = ("id", "product_category", "repair_status", "event_date", "problem", "country")
        self._pick = itemgetter(*(columns.index(name) for name in names))

    def to_record(self, fields: list[str], used_ids: set[str]) -> RepairRecord:
        if len(fields) != self._width:
            raise RejectedRow("wrong number of fields")
        row_id, category, status_text, date_text, problem, country = self._pick(fields)
        if not row_id.strip():
            raise RejectedRow("empty id")
        if not category.strip():
            raise RejectedRow("empty product_category")
        if row_id in used_ids:
            raise RejectedRow("duplicate id")
        status = _STATUSES.get(status_text)
        if status is None:
            raise RejectedRow("unknown repair_status")
        return RepairRecord(row_id, category, status, problem, country, _to_date(date_text))


def _check_columns(columns: list[str], file_name: str) -> None:
    missing = [name for name in REQUIRED_COLUMNS if name not in columns]
    if missing:
        raise DataError(f"{file_name}: missing columns: {', '.join(missing)}")
    repeated = [name or "(blank)" for name, count in Counter(columns).items() if count > 1]
    if repeated:
        raise DataError(f"{file_name}: repeated column names: {', '.join(repeated)}")


def _to_date(text: str) -> date:
    if not _DATE_SHAPE.fullmatch(text):
        raise RejectedRow("event_date is not YYYY-MM-DD")
    try:
        return date.fromisoformat(text)
    except ValueError:
        # "from None" keeps the row's contents out of any traceback.
        raise RejectedRow("event_date is not a real date") from None
