"""Count repair outcomes."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from fix_or_bin.config import COUNTRY
from fix_or_bin.loader import RepairRecord, RepairStatus


@dataclass(frozen=True)
class Summary:
    fixed: int
    repairable: int
    end_of_life: int
    unknown: int

    @property
    def known(self) -> int:
        return self.fixed + self.repairable + self.end_of_life

    @property
    def total(self) -> int:
        return self.known + self.unknown


def summarise(records: Iterable[RepairRecord], category: str) -> Summary:
    counts = Counter(
        record.status for record in records if record.country == COUNTRY and record.product_category == category
    )
    return Summary(
        fixed=counts[RepairStatus.FIXED],
        repairable=counts[RepairStatus.REPAIRABLE],
        end_of_life=counts[RepairStatus.END_OF_LIFE],
        unknown=counts[RepairStatus.UNKNOWN],
    )


def percentage(count: int, total: int) -> int:
    """Whole percentage with halves rounded up. Integers only, as round() sends halves to even."""
    return (200 * count + total) // (2 * total)
