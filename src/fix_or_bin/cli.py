"""Check what was typed and print the answer. All output is ASCII for older Windows terminals."""

import sys
from pathlib import Path

from fix_or_bin.config import ITEMS, MIN_KNOWN_OUTCOMES, SAMPLE_PATH, Item
from fix_or_bin.loader import DataError, load_records
from fix_or_bin.summary import Summary, percentage, summarise

EXIT_OK = 0
EXIT_DATA_ERROR = 1
EXIT_REFUSED = 2

_ITEM_NAMES = ", ".join(item.name for item in ITEMS)
_MICROWAVE_MESSAGE = "No odds for a microwave: opening or repairing one is dangerous. Take it to a qualified repairer."
_EMPTY_MESSAGE = f"Type an item. Choose one of: {_ITEM_NAMES}."
_UNKNOWN_MESSAGE = f"Sorry, we don't cover that item. Choose one of: {_ITEM_NAMES}."
_CREDIT = "Data format: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0."


class _Refusal(Exception):
    """The message explains why there are no odds. It never repeats the input."""


def main(argv: list[str] | None = None, data_path: Path = SAMPLE_PATH) -> int:
    words = sys.argv[1:] if argv is None else argv
    try:
        item = _choose_item(" ".join(words))
        result = load_records(data_path)
    except _Refusal as refusal:
        _print_error(str(refusal))
        return EXIT_REFUSED
    except DataError as error:
        _print_error(f"Error: {error}")
        return EXIT_DATA_ERROR
    print("\n".join(_answer(item, summarise(result.records, item.category), result.rejected)))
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


def _print_error(message: str) -> None:
    # A file name may hold characters the terminal cannot show.
    print(message.encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)


def _answer(item: Item, summary: Summary, rejected: int) -> list[str]:
    lines = [item.category, *_outcome_lines(summary)]
    if rejected:
        lines.append(f"Skipped {rejected} unusable {'row' if rejected == 1 else 'rows'}.")
    lines.append(f"Based on {summary.total} repair records: sample data, made up for testing, not real repairs.")
    lines.append(_CREDIT)
    return lines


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
    return lines
