"""Count repair outcomes."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from fix_or_bin.config import COUNTRY
from fix_or_bin.loader import Barrier, RepairRecord, RepairStatus


@dataclass(frozen=True)
class Summary:
    fixed: int
    repairable: int
    end_of_life: int
    unknown: int
    # End-of-life records only, most common first. Reasons with no records are left out.
    reasons: tuple[tuple[Barrier, int], ...] = ()

    @property
    def reasons_recorded(self) -> int:
        return sum(count for _, count in self.reasons)

    @property
    def known(self) -> int:
        return self.fixed + self.repairable + self.end_of_life

    @property
    def total(self) -> int:
        return self.known + self.unknown


def summarise(records: Iterable[RepairRecord], category: str) -> Summary:
    pairs = Counter(
        (record.status, record.barrier)
        for record in records
        if record.country == COUNTRY and record.product_category == category
    )
    counts: Counter[RepairStatus] = Counter()
    barriers: Counter[Barrier] = Counter()
    for (status, barrier), count in pairs.items():
        counts[status] += count
        if status is RepairStatus.END_OF_LIFE and barrier is not None:
            barriers[barrier] += count
    # The sort is stable, so starting in enum order settles ties.
    in_enum_order = [(barrier, barriers[barrier]) for barrier in Barrier if barriers[barrier]]
    return Summary(
        fixed=counts[RepairStatus.FIXED],
        repairable=counts[RepairStatus.REPAIRABLE],
        end_of_life=counts[RepairStatus.END_OF_LIFE],
        unknown=counts[RepairStatus.UNKNOWN],
        reasons=tuple(sorted(in_enum_order, key=lambda reason: reason[1], reverse=True)),
    )


def percentage(count: int, total: int) -> int:
    """Whole percentage with halves rounded up. Integers only, as round() sends halves to even."""
    return (200 * count + total) // (2 * total)
