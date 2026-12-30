"""Check what was typed and print the answer. All output is ASCII for older Windows terminals."""

import sys
from datetime import timedelta
from pathlib import Path

from fix_or_bin.config import HELD_BACK_FROM, ITEMS, MIN_KNOWN_OUTCOMES, SAMPLE_PATH, Item
from fix_or_bin.console import print_error
from fix_or_bin.dataset import Dataset, load_dataset
from fix_or_bin.loader import DataError
from fix_or_bin.summary import Summary, percentage, summarise

EXIT_OK = 0
EXIT_DATA_ERROR = 1
EXIT_REFUSED = 2

_ITEM_NAMES = ", ".join(item.name for item in ITEMS)
_MICROWAVE_MESSAGE = "No odds for a microwave: opening or repairing one is dangerous. Take it to a qualified repairer."
_EMPTY_MESSAGE = f"Type an item. Choose one of: {_ITEM_NAMES}."
_UNKNOWN_MESSAGE = f"Sorry, we don't cover that item. Choose one of: {_ITEM_NAMES}."
_SAMPLE_CREDIT = "Data format: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0."
_REAL_LIMITS = "Volunteers did these repairs, so your own result may differ."
_REAL_CREDIT = (
    "Data: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0. Filtered to UK records by Fix or Bin."
)


class _Refusal(Exception):
    """The message explains why there are no odds. It never repeats the input."""


def main(argv: list[str] | None = None, data_path: Path = SAMPLE_PATH) -> int:
    words = sys.argv[1:] if argv is None else argv
    try:
        item = _choose_item(" ".join(words))
        dataset = load_dataset(data_path)
    except _Refusal as refusal:
        print_error(str(refusal))
        return EXIT_REFUSED
    except DataError as error:
        print_error(f"Error: {error}")
        return EXIT_DATA_ERROR
    print("\n".join(_answer(item, summarise(dataset.records, item.category), dataset)))
    return EXIT_OK


def _choose_item(typed: str) -> Item:
    name = typed.strip().lower()
    # Safety rule: this comes before every other check.
    if "microwave" in name:
        raise _Refusal(_MICROWAVE_MESSAGE)
    if not name:
        raise _Refusal(_EMPTY_MESSAGE)
    for item in ITEMS:
        if item.name == name:
            return item
    raise _Refusal(_UNKNOWN_MESSAGE)


def _answer(item: Item, summary: Summary, dataset: Dataset) -> list[str]:
    lines = [item.category, *_outcome_lines(summary)]
    if dataset.rejected:
        lines.append(f"Skipped {dataset.rejected} unusable {'row' if dataset.rejected == 1 else 'rows'}.")
    lines.extend(_real_source(summary) if dataset.real else _sample_source(summary))
    return lines


def _real_source(summary: Summary) -> list[str]:
    last = HELD_BACK_FROM - timedelta(days=1)
    based_on = (
        f"Based on {summary.total} UK repair records from community repair events, up to {last.day} {last:%B %Y}."
    )
    return [based_on, _REAL_LIMITS, _REAL_CREDIT]


def _sample_source(summary: Summary) -> list[str]:
    based_on = f"Based on {summary.total} repair records: sample data, made up for testing, not real repairs."
    return [based_on, _SAMPLE_CREDIT]


def _outcome_lines(summary: Summary) -> list[str]:
    if summary.known < MIN_KNOWN_OUTCOMES:
        return [
            f"Not enough data: {summary.known} repairs with a known outcome, at least {MIN_KNOWN_OUTCOMES} needed.",
            f"Unknown outcome: {summary.unknown}",
        ]
    outcomes = (
        ("Fixed", summary.fixed),
        ("Repairable, but not fixed", summary.repairable),
        ("End of life", summary.end_of_life),
    )
    lines = [f"{label}: {count} of {summary.known} ({percentage(count, summary.known)}%)" for label, count in outcomes]
    lines.append(f"Unknown outcome: {summary.unknown} (left out of the percentages)")
    lines.extend(_reason_lines(summary))
    return lines


def _reason_lines(summary: Summary) -> list[str]:
    heading = "Why end-of-life items could not be repaired"
    recorded = summary.reasons_recorded
    if recorded < MIN_KNOWN_OUTCOMES:
        noun = "reason" if recorded == 1 else "reasons"
        return [f"{heading}: not enough data ({recorded} {noun} recorded, at least {MIN_KNOWN_OUTCOMES} needed)."]
    reasons = [
        f"- {barrier.value}: {count} of {recorded} ({percentage(count, recorded)}%)"
        for barrier, count in summary.reasons
    ]
    return [
        f"{heading} (reason recorded for {recorded} of {summary.end_of_life}):",
        *reasons,
        "No reasons are recorded for repairable items that were not fixed.",
    ]
