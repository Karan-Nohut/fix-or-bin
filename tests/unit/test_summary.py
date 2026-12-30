from datetime import date

import pytest

from fix_or_bin.loader import Barrier, RepairRecord, RepairStatus
from fix_or_bin.summary import Summary, percentage, summarise


def _record(
    status: RepairStatus, category: str = "Lamp", country: str = "GBR", barrier: Barrier | None = None
) -> RepairRecord:
    return RepairRecord("a", category, status, "", country, date(2024, 3, 15), barrier)


def test_counts_only_the_exact_category() -> None:
    records = [_record(status) for status in RepairStatus]
    records += [_record(RepairStatus.FIXED, "lamp"), _record(RepairStatus.FIXED, "Kettle")]
    records += [_record(RepairStatus.FIXED, country="DEU"), _record(RepairStatus.FIXED, country="")]

    summary = summarise(records, "Lamp")

    assert summary == Summary(fixed=1, repairable=1, end_of_life=1, unknown=1)
    assert (summary.known, summary.total) == (3, 4)


@pytest.mark.parametrize(
    ("count", "total", "expected"),
    [(0, 40, 0), (1, 200, 1), (29, 200, 15), (57, 200, 29), (1, 201, 0), (2, 3, 67), (40, 40, 100)],
)
def test_percentage_rounds_exact_halves_up(count: int, total: int, expected: int) -> None:
    assert percentage(count, total) == expected


def test_reasons_are_most_common_first_with_ties_in_enum_order() -> None:
    barriers = [Barrier.OTHER, Barrier.NO_PARTS, Barrier.WORN_OUT, Barrier.WORN_OUT, None]

    summary = summarise([_record(RepairStatus.END_OF_LIFE, barrier=barrier) for barrier in barriers], "Lamp")

    assert summary.reasons == ((Barrier.WORN_OUT, 2), (Barrier.NO_PARTS, 1), (Barrier.OTHER, 1))
    assert (summary.end_of_life, summary.reasons_recorded) == (5, 4)
