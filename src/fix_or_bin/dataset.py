"""Choose between the prepared real data and the made-up sample."""

import json
from dataclasses import dataclass
from pathlib import Path

from fix_or_bin.config import HELD_BACK_FROM, companion_path, prepared_path
from fix_or_bin.loader import DataError, RepairRecord, load_records


@dataclass(frozen=True)
class Dataset:
    records: tuple[RepairRecord, ...]
    rejected: int
    real: bool


def load_dataset(sample_path: Path) -> Dataset:
    """A damaged prepared file is an error. It is never silently swapped for the sample."""
    prepared = prepared_path()
    if prepared.exists():
        return Dataset(_load_prepared(prepared), rejected=0, real=True)
    result = load_records(sample_path)
    return Dataset(result.records, result.rejected, real=False)


def _load_prepared(path: Path) -> tuple[RepairRecord, ...]:
    expected = _expected_records(companion_path(path))
    try:
        result = load_records(path)
    except DataError as error:
        # The loader's own message can name what is in the file, so it is not repeated.
        raise _damaged("it cannot be read as repair records") from error
    if result.rejected:
        raise _damaged(f"unusable rows: {result.rejected}")
    if len(result.records) != expected:
        raise _damaged("its record count does not match")
    # Such a record belongs to the final test, so it must never reach the odds.
    if any(record.event_date >= HELD_BACK_FROM for record in result.records):
        raise _damaged("it holds records from the held-back period")
    return result.records


def _expected_records(path: Path) -> int:
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError) as error:
        raise _damaged("its companion file is missing or unreadable") from error
    records = meta.get("records") if isinstance(meta, dict) else None
    # type(), because JSON true would otherwise pass as the number 1.
    if type(records) is not int or not isinstance(meta.get("source_sha256"), str):
        raise _damaged("its companion file is not in the expected form")
    return records


def _damaged(reason: str) -> DataError:
    return DataError(
        f"the prepared data is damaged ({reason}). To rebuild it, run "
        "python -m fix_or_bin.prepare with a new, empty subfolder of your held-back folder (see README.md)."
    )
