"""Acceptance tests for slice 1.3 (docs/plans/slice-1.3.md). Only the public interface is used.

Every record here is made up.
"""

import logging
import re
import subprocess
import sys
from pathlib import Path

import pytest
from test_first_odds import _cli, _few_reasons, _loader, _not_enough, _row, _write
from test_real_uk_records import REAL_LINES, _put_prepared

BARRIERS = (
    "Spare parts not available",
    "Spare parts too expensive",
    "No way to open product",
    "Repair information not available",
    "Lack of equipment",
    "Product too worn out",
    "Other reason",
)
NO_PARTS, DEAR_PARTS, NO_OPENING, NO_INFORMATION, NO_EQUIPMENT, WORN_OUT, OTHER = BARRIERS

COLUMN = "repair_barrier_if_end_of_life"
REPAIRABLE_NOTE = "No reasons are recorded for repairable items that were not fixed."
LOG_PHRASE = f"unrecognised {COLUMN}"
UNRECOGNISED = "PRIVATE-REASON-TEXT"

Rows = list[dict[str, str]]


def _reasons(reason: str, count: int, status: str = "End of life", prefix: str = "r", **fields: str) -> Rows:
    name = f"{prefix}-{status}-{reason}"
    return [_row(f"{name}-{n}", status, **{COLUMN: reason, **fields}) for n in range(count)]


def _plain(status: str, count: int) -> Rows:
    return [_row(f"p-{status}-{n}", status) for n in range(count)]


def _listed(recorded: int, end_of_life: int, *shown: tuple[str, int, int]) -> list[str]:
    header = f"Why end-of-life items could not be repaired (reason recorded for {recorded} of {end_of_life}):"
    lines = [f"- {reason}: {count} of {recorded} ({percent}%)" for reason, count, percent in shown]
    return [header, *lines, REPAIRABLE_NOTE]


def _output(
    outcomes: tuple[str, str, str, str], reason_lines: list[str], records: int, real: bool = False, skipped: int = 0
) -> str:
    """The whole output for a lamp. The outcome lines are written out in each test."""
    lines = ["Lamp", *outcomes, *reason_lines]
    if skipped:
        lines.append(f"Skipped {skipped} unusable rows.")
    if real:
        based_on = f"Based on {records} UK repair records from community repair events, up to 31 July 2025."
        lines += [based_on, *REAL_LINES]
    else:
        lines += [
            f"Based on {records} repair records: sample data, made up for testing, not real repairs.",
            "Data format: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0.",
        ]
    return "\n".join(lines) + "\n"


def _end_of_life_only(count: int) -> tuple[str, str, str, str]:
    return (
        f"Fixed: 0 of {count} (0%)",
        f"Repairable, but not fixed: 0 of {count} (0%)",
        f"End of life: {count} of {count} (100%)",
        "Unknown outcome: 0 (left out of the percentages)",
    )


def _lamp(capsys: pytest.CaptureFixture[str], directory: Path, rows: Rows) -> str:
    assert _cli().main(["lamp"], data_path=_write(directory, rows)) == 0
    out = str(capsys.readouterr().out)
    assert out.isascii()
    return out


# --- Check 3: the reasons, and how many records had one ---

SEVERAL_OUTCOMES = (
    "Fixed: 6 of 60 (10%)",
    "Repairable, but not fixed: 4 of 60 (7%)",
    "End of life: 50 of 60 (83%)",
    "Unknown outcome: 2 (left out of the percentages)",
)
# 40 recorded reasons. 15 of 40 is 37.5% and 5 of 40 is 12.5%, so both round up.
SEVERAL_LINES = _listed(
    40,
    50,
    (WORN_OUT, 15, 38),
    (NO_OPENING, 10, 25),
    (NO_PARTS, 5, 13),
    (DEAR_PARTS, 5, 13),
    (OTHER, 5, 13),
)


def _several() -> Rows:
    # Written with the tied reasons in reverse, so that file order cannot give the right answer.
    return [
        *_reasons(OTHER, 5),
        *_reasons(DEAR_PARTS, 5),
        *_reasons(NO_PARTS, 5),
        *_reasons(NO_OPENING, 10),
        *_reasons(WORN_OUT, 15),
        *_reasons("", 10),
        *_plain("Fixed", 6),
        *_plain("Repairable", 4),
        *_plain("Unknown", 2),
    ]


def test_reasons_are_listed_most_common_first(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out = _lamp(capsys, tmp_path, _several())

    assert out == _output(SEVERAL_OUTCOMES, SEVERAL_LINES, 62)


def test_equal_counts_keep_the_enum_order(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    rows = [row for reason in reversed(BARRIERS) for row in _reasons(reason, 5)]

    out = _lamp(capsys, tmp_path, rows)

    # 5 of 35 is 14.29%.
    lines = _listed(35, 35, *((reason, 5, 14) for reason in BARRIERS))
    assert out == _output(_end_of_life_only(35), lines, 35)


def test_reason_lines_come_before_the_skipped_rows_line(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    rows = [*_reasons(WORN_OUT, 30), _row("bad-1", "Mended"), _row("bad-2", "Mended")]

    out = _lamp(capsys, tmp_path, rows)

    assert out == _output(_end_of_life_only(30), _listed(30, 30, (WORN_OUT, 30, 100)), 30, skipped=2)


# --- Check 4: the minimum of 30 recorded reasons ---


@pytest.mark.parametrize("recorded", [0, 1, 29])
def test_fewer_than_30_reasons_is_not_enough(capsys: pytest.CaptureFixture[str], tmp_path: Path, recorded: int) -> None:
    rows = [*_reasons(WORN_OUT, recorded), *_reasons("", 20), *_reasons("   ", 20, prefix="s")]

    out = _lamp(capsys, tmp_path, rows)

    total = recorded + 40
    assert out == _output(_end_of_life_only(total), [_few_reasons(recorded)], total)


def test_one_reason_is_written_in_the_singular(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out = _lamp(capsys, tmp_path, [*_plain("Fixed", 29), *_reasons(NO_PARTS, 1)])

    expected = "Why end-of-life items could not be repaired: not enough data (1 reason recorded, at least 30 needed)."
    assert expected in out.splitlines()


def test_no_end_of_life_records_is_not_enough(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    out = _lamp(capsys, tmp_path, _plain("Fixed", 30))

    outcomes = (
        "Fixed: 30 of 30 (100%)",
        "Repairable, but not fixed: 0 of 30 (0%)",
        "End of life: 0 of 30 (0%)",
        "Unknown outcome: 0 (left out of the percentages)",
    )
    assert out == _output(outcomes, [_few_reasons(0)], 30)


def test_30_reasons_gives_percentages_and_blanks_are_not_counted(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    rows = [*_reasons(WORN_OUT, 30), *_reasons("", 5), *_reasons("   ", 5, prefix="s")]

    out = _lamp(capsys, tmp_path, rows)

    assert out == _output(_end_of_life_only(40), _listed(30, 40, (WORN_OUT, 30, 100)), 40)


def test_spaces_around_a_reason_are_ignored(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    rows = [
        *_reasons(f"  {NO_EQUIPMENT}", 10),
        *_reasons(f"{NO_EQUIPMENT}   ", 10),
        *_reasons(f" {NO_INFORMATION} ", 10),
        *_reasons(NO_EQUIPMENT, 10),
    ]

    out = _lamp(capsys, tmp_path, rows)

    lines = _listed(40, 40, (NO_EQUIPMENT, 30, 75), (NO_INFORMATION, 10, 25))
    assert out == _output(_end_of_life_only(40), lines, 40)


def test_too_few_known_outcomes_shows_nothing_about_reasons(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    rows = [*_reasons(WORN_OUT, 29), *_reasons(WORN_OUT, 10, "Unknown")]

    out = _lamp(capsys, tmp_path, rows)

    assert out == _not_enough(29, 10, 39)


# --- Check 6: unrecognised reasons ---


def _unrecognised() -> Rows:
    # A different case is "any other text" too. The non-ASCII one must not reach the terminal.
    return [
        *_reasons(UNRECOGNISED, 1),
        *_reasons(f"{UNRECOGNISED} c\u00e2ble ab\u00eem\u00e9", 1),
        *_reasons("product TOO worn out", 1),
        *_reasons(WORN_OUT, 27),
    ]


UNRECOGNISED_LINES = _listed(30, 30, (WORN_OUT, 27, 90), (OTHER, 3, 10))
PRIVATE = (UNRECOGNISED, "c\u00e2ble", "product TOO worn out")


def test_unrecognised_reason_is_counted_as_other_and_kept(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    caplog.set_level(logging.DEBUG)

    assert _cli().main(["lamp"], data_path=_write(tmp_path, _unrecognised())) == 0

    captured = capsys.readouterr()
    assert captured.out == _output(_end_of_life_only(30), UNRECOGNISED_LINES, 30)
    for text in PRIVATE:
        assert text not in captured.out + captured.err + caplog.text


def test_unrecognised_reasons_are_logged_once_with_their_number(
    caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    path = _write(tmp_path, _unrecognised())
    caplog.set_level(logging.DEBUG)

    result = _loader().load_records(path)

    assert (len(result.records), result.rejected) == (30, 0)
    messages = [record.getMessage() for record in caplog.records]
    (message,) = [message for message in messages if LOG_PHRASE in message]
    assert re.search(r"\b3\b", message.replace(str(path), ""))
    for text in PRIVATE:
        assert text not in caplog.text


def test_unrecognised_text_never_reaches_the_real_terminal() -> None:
    _put_prepared(_unrecognised())

    done = subprocess.run([sys.executable, "-m", "fix_or_bin", "lamp"], capture_output=True, text=True, timeout=60)

    assert done.returncode == 0, done.stderr
    assert done.stdout == _output(_end_of_life_only(30), UNRECOGNISED_LINES, 30, real=True)
    for text in PRIVATE:
        assert text not in done.stdout + done.stderr


# --- The new field ---


def test_barrier_values_are_in_the_planned_order() -> None:
    assert [barrier.value for barrier in _loader().Barrier] == list(BARRIERS)


def test_loaded_end_of_life_records_have_a_barrier(tmp_path: Path) -> None:
    values = [*BARRIERS[:-1], f"  {NO_PARTS}  ", "", "   ", UNRECOGNISED]
    rows = [_row(f"t-{n}", "End of life", **{COLUMN: value}) for n, value in enumerate(values)]
    loader = _loader()

    result = loader.load_records(_write(tmp_path, rows))

    expected = [*(loader.Barrier(value) for value in BARRIERS[:-1]), loader.Barrier(NO_PARTS)]
    assert [record.barrier for record in result.records] == [*expected, None, None, loader.Barrier(OTHER)]
    assert result.rejected == 0


# --- Check 7: other outcomes and other countries ---


@pytest.mark.parametrize("reason", [NO_PARTS, UNRECOGNISED])
@pytest.mark.parametrize("status", ["Fixed", "Repairable", "Unknown"])
def test_reasons_on_other_outcomes_change_nothing(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, status: str, reason: str
) -> None:
    rows = [*_reasons(WORN_OUT, 30), *_reasons(reason, 40, status, prefix="x")]

    out = _lamp(capsys, tmp_path, rows)

    counts = {
        "Fixed": ("40 of 70 (57%)", "0 of 70 (0%)", "30 of 70 (43%)", 0, 70),
        "Repairable": ("0 of 70 (0%)", "40 of 70 (57%)", "30 of 70 (43%)", 0, 70),
        "Unknown": ("0 of 30 (0%)", "0 of 30 (0%)", "30 of 30 (100%)", 40, 70),
    }
    fixed, repairable, end_of_life, unknown, records = counts[status]
    outcomes = (
        f"Fixed: {fixed}",
        f"Repairable, but not fixed: {repairable}",
        f"End of life: {end_of_life}",
        f"Unknown outcome: {unknown} (left out of the percentages)",
    )
    assert out == _output(outcomes, _listed(30, 30, (WORN_OUT, 30, 100)), records)


@pytest.mark.parametrize("country", ["DEU", "FRA", "USA", ""])
def test_reasons_from_another_country_change_nothing(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, country: str
) -> None:
    foreign = [
        *_reasons(NO_PARTS, 40, prefix="x", country=country),
        *_reasons(UNRECOGNISED, 5, prefix="x", country=country),
    ]

    out = _lamp(capsys, tmp_path, [*_reasons(WORN_OUT, 30), *foreign])

    assert out == _output(_end_of_life_only(30), _listed(30, 30, (WORN_OUT, 30, 100)), 30)


def test_reasons_for_another_item_are_not_counted(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    kettles = _reasons(NO_PARTS, 40, prefix="k", category="Kettle")

    out = _lamp(capsys, tmp_path, [*_reasons(WORN_OUT, 30), *kettles])

    assert out == _output(_end_of_life_only(30), _listed(30, 30, (WORN_OUT, 30, 100)), 30)


# --- Prepared real data ---


def test_prepared_data_shows_the_reasons_with_the_real_wording(capsys: pytest.CaptureFixture[str]) -> None:
    _put_prepared(_several())

    assert _cli().main(["lamp"]) == 0

    assert capsys.readouterr().out == _output(SEVERAL_OUTCOMES, SEVERAL_LINES, 62, real=True)
