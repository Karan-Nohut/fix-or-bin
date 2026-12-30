"""Acceptance tests for slice 1.1 (docs/plans/slice-1.1.md). Only the public interface is used."""

import csv
import importlib
import logging
import re
import socket
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path
from types import ModuleType
from typing import NoReturn

import pytest

ROOT = Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "src" / "fix_or_bin" / "sample_data.csv"
WORKFLOW = ROOT / ".github" / "workflows" / "checks.yml"

COLUMNS = (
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
ITEMS = ("lamp", "vacuum", "laptop", "toaster", "kettle")
# Assumption: the plan does not name the category values. These follow the Open Repair Alliance names.
CATEGORIES = {item: item.capitalize() for item in ITEMS}

CREDIT = "Data format: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0."


def _cli() -> ModuleType:
    # Imported inside each test so that every test fails on its own while the feature is missing.
    return importlib.import_module("fix_or_bin.cli")


def _loader() -> ModuleType:
    return importlib.import_module("fix_or_bin.loader")


def _row(row_id: str, status: str = "Fixed", category: str = "Lamp", **fields: str) -> dict[str, str]:
    row = dict.fromkeys(COLUMNS, "")
    row.update(
        id=row_id,
        data_provider="Test",
        country="GBR",
        product_category=category,
        repair_status=status,
        event_date="2024-03-15",
        problem="does not switch on",
    )
    row.update(fields)
    return row


def _rows(fixed: int = 0, repairable: int = 0, end_of_life: int = 0, unknown: int = 0) -> list[dict[str, str]]:
    statuses = ["Fixed"] * fixed + ["Repairable"] * repairable + ["End of life"] * end_of_life + ["Unknown"] * unknown
    return [_row(f"t-{number}", status) for number, status in enumerate(statuses)]


def _values(row: dict[str, str]) -> list[str]:
    return [row[column] for column in COLUMNS]


def _write(
    directory: Path,
    lines: Sequence[dict[str, str] | list[str]],
    columns: Sequence[str] = COLUMNS,
    encoding: str = "utf-8",
) -> Path:
    path = directory / "records.csv"
    with path.open("w", encoding=encoding, newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for line in lines:
            writer.writerow([line[column] for column in columns] if isinstance(line, dict) else line)
    return path


def _based_on(records: int) -> str:
    return f"Based on {records} repair records: sample data, made up for testing, not real repairs."


def _few_reasons(recorded: int) -> str:
    noun = "reason" if recorded == 1 else "reasons"
    return (
        "Why end-of-life items could not be repaired: "
        f"not enough data ({recorded} {noun} recorded, at least 30 needed)."
    )


def _odds(
    item: str,
    counts: tuple[int, int, int],
    percentages: tuple[int, int, int],
    unknown: int,
    records: int,
    skipped: int = 0,
    reasons: int = 0,
) -> str:
    known = sum(counts)
    labels = ("Fixed", "Repairable, but not fixed", "End of life")
    lines = [item.capitalize()]
    lines += [
        f"{label}: {count} of {known} ({percent}%)"
        for label, count, percent in zip(labels, counts, percentages, strict=True)
    ]
    lines.append(f"Unknown outcome: {unknown} (left out of the percentages)")
    lines.append(_few_reasons(reasons))
    if skipped:
        lines.append(f"Skipped {skipped} unusable rows.")
    lines += [_based_on(records), CREDIT]
    return "\n".join(lines) + "\n"


def _not_enough(known: int, unknown: int, records: int, skipped: int = 0) -> str:
    lines = [
        "Lamp",
        f"Not enough data: {known} repairs with a known outcome, at least 30 needed.",
        f"Unknown outcome: {unknown}",
    ]
    if skipped:
        lines.append(f"Skipped {skipped} unusable rows.")
    lines += [_based_on(records), CREDIT]
    return "\n".join(lines) + "\n"


# --- Checks 2, 3, 4, 9: the packaged sample ---


@pytest.mark.parametrize(
    ("item", "counts", "percentages", "unknown", "records", "reasons"),
    [
        ("lamp", (24, 10, 6), (60, 25, 15), 4, 44, 6),
        ("vacuum", (20, 15, 10), (44, 33, 22), 3, 48, 10),
        ("laptop", (18, 12, 6), (50, 33, 17), 6, 42, 6),
        ("toaster", (21, 3, 6), (70, 10, 20), 0, 30, 6),
        ("kettle", (8, 6, 18), (25, 19, 56), 2, 34, 18),
    ],
)
def test_sample_odds_match_the_hand_worked_table(
    capsys: pytest.CaptureFixture[str],
    item: str,
    counts: tuple[int, int, int],
    percentages: tuple[int, int, int],
    unknown: int,
    records: int,
    reasons: int,
) -> None:
    code = _cli().main([item])

    out = capsys.readouterr().out
    assert code == 0
    assert out == _odds(item, counts, percentages, unknown, records, reasons=reasons)
    assert out.isascii()


@pytest.mark.parametrize("typed", ["  LAMP  ", "Lamp", "lAmP "])
def test_capitals_and_surrounding_spaces_are_accepted(capsys: pytest.CaptureFixture[str], typed: str) -> None:
    assert _cli().main([typed]) == 0
    assert capsys.readouterr().out == _odds("lamp", (24, 10, 6), (60, 25, 15), 4, 44, reasons=6)


def test_no_argv_reads_the_command_line(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["fix_or_bin", "kettle"])

    assert _cli().main() == 0
    assert capsys.readouterr().out.startswith("Kettle\nFixed: 8 of 32 (25%)\n")


def test_percentages_round_halves_up(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    path = _write(tmp_path, _rows(fixed=5, repairable=25, end_of_life=10))

    assert _cli().main(["lamp"], data_path=path) == 0
    assert capsys.readouterr().out == _odds("lamp", (5, 25, 10), (13, 63, 25), 0, 40)


# --- Check 5: the minimum of 30 known outcomes ---


@pytest.mark.parametrize("unknown", [0, 5])
def test_29_known_outcomes_is_not_enough(capsys: pytest.CaptureFixture[str], tmp_path: Path, unknown: int) -> None:
    path = _write(tmp_path, _rows(fixed=20, repairable=5, end_of_life=4, unknown=unknown))

    code = _cli().main(["lamp"], data_path=path)

    out = capsys.readouterr().out
    assert code == 0
    assert out == _not_enough(29, unknown, 29 + unknown)
    assert "%" not in out
    assert "Fixed" not in out
    assert out.isascii()


def test_exactly_30_known_outcomes_gives_odds_from_uk_records_only(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    rows = _rows(fixed=10, repairable=10, end_of_life=10)
    foreign = [_row(f"f-{number}", country=country) for number, country in enumerate(["DEU", "FRA", "POL"] * 10)]
    path = _write(tmp_path, [*rows, *foreign])

    assert _cli().main(["lamp"], data_path=path) == 0
    assert capsys.readouterr().out == _odds("lamp", (10, 10, 10), (33, 33, 33), 0, 30)


@pytest.mark.parametrize("category", [None, "Kettle"])
def test_no_records_for_the_item_is_not_enough(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, category: str | None
) -> None:
    rows = [] if category is None else [_row(f"t-{number}", category=category) for number in range(40)]
    path = _write(tmp_path, rows)

    assert _cli().main(["lamp"], data_path=path) == 0
    assert capsys.readouterr().out == _not_enough(0, 0, 0)


# --- Check 6: microwave, empty and unknown input ---


def _assert_refused(capsys: pytest.CaptureFixture[str], argv: list[str], expected: Sequence[str]) -> str:
    code = _cli().main(argv)

    captured = capsys.readouterr()
    assert code == 2
    assert captured.out == ""
    assert captured.err.isascii()
    for text in expected:
        assert text in captured.err
    return str(captured.err)


@pytest.mark.parametrize(
    "argv",
    [
        ["microwave"],
        ["MICROWAVE"],
        ["  Microwave  "],
        ["Microwave oven"],
        ["Microwave", "oven"],
        ["microwaves"],
    ],
)
def test_microwave_is_refused_as_dangerous(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    _assert_refused(capsys, argv, ["microwave", "dangerous"])


def test_microwave_message_does_not_repeat_the_input(capsys: pytest.CaptureFixture[str]) -> None:
    error = _assert_refused(capsys, ["zzyzx microwave"], ["microwave", "dangerous"])

    assert "zzyzx" not in error.lower()


@pytest.mark.parametrize("argv", [[], [""], ["   "], ["", " "]])
def test_empty_input_asks_for_an_item(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    _assert_refused(capsys, argv, ["Type an item", *ITEMS])


@pytest.mark.parametrize(
    "argv",
    [
        ["fridge"],
        ["lamps"],
        ["desk lamp"],
        ["lamp", "shade"],
        ["czajnik elektryczny"],
        ["\u0447\u0430\u0439\u043d\u0438\u043a"],
        ["--file=other.csv"],
    ],
)
def test_unknown_item_is_refused_without_repeating_it(capsys: pytest.CaptureFixture[str], argv: list[str]) -> None:
    error = _assert_refused(capsys, argv, ["don't cover that item", *ITEMS])

    assert " ".join(argv).lower() not in error.lower()


@pytest.mark.parametrize("item", ["microwave", "fridge", ""])
def test_item_is_checked_before_the_data_is_loaded(tmp_path: Path, item: str) -> None:
    assert _cli().main([item], data_path=tmp_path / "absent.csv") == 2


# --- Check 7: bad rows ---

SECRET = "PRIVATE-ROW-TEXT"


def _bad(**fields: str) -> list[str]:
    row = _row(f"{SECRET}-id", brand=SECRET, problem=SECRET)
    row.update(fields)
    return _values(row)


BAD_ROWS = {
    "empty id": _bad(id=""),
    "empty category": _bad(product_category=""),
    "duplicate id": _bad(id="t-0"),
    "unknown status": _bad(repair_status=f"{SECRET}-status"),
    "empty status": _bad(repair_status=""),
    "impossible date": _bad(event_date="2023-02-29"),
    "wrong date order": _bad(event_date="15-03-2024"),
    "date without dashes": _bad(event_date="20240315"),
    "empty date": _bad(event_date=""),
    "too few fields": _bad()[:-1],
    "too many fields": [*_bad(), SECRET],
}


@pytest.mark.parametrize("bad_row", BAD_ROWS.values(), ids=BAD_ROWS.keys())
def test_bad_row_is_rejected_counted_and_logged(
    caplog: pytest.LogCaptureFixture, tmp_path: Path, bad_row: list[str]
) -> None:
    good = _rows(fixed=12)
    path = _write(tmp_path, [*good[:11], bad_row, good[11]])  # header is line 1, so the bad row is line 13
    caplog.set_level(logging.DEBUG)

    result = _loader().load_records(path)

    assert result.rejected == 1
    assert [record.id for record in result.records] == [row["id"] for row in good]
    warnings = [record.getMessage() for record in caplog.records if record.levelno == logging.WARNING]
    assert any(re.search(r"\b13\b", message.replace(str(path), "")) for message in warnings)
    assert SECRET not in caplog.text
    assert all(SECRET not in record.getMessage() for record in caplog.records)


def test_each_reason_and_the_total_are_logged(caplog: pytest.LogCaptureFixture, tmp_path: Path) -> None:
    reasons = ["empty id", "empty category", "duplicate id", "unknown status", "impossible date", "too few fields"]
    path = _write(tmp_path, [*_rows(fixed=20), *(BAD_ROWS[reason] for reason in reasons)])
    caplog.set_level(logging.DEBUG)

    assert _loader().load_records(path).rejected == 6

    messages = [record.getMessage().replace(str(path), "") for record in caplog.records]
    per_row: list[str] = []
    for line in range(22, 28):
        matches = [message for message in messages if re.search(rf"\b{line}\b", message)]
        assert len(matches) == 1, f"expected one log message for line {line}"
        per_row.append(re.sub(r"\d+", "", matches[0]))
    assert len(set(per_row)) == len(reasons), "each message must give its own reason"
    assert any(re.search(r"\b6\b", message) for message in messages)


def test_id_of_a_rejected_row_can_still_be_used(tmp_path: Path) -> None:
    path = _write(tmp_path, [_row("t-1", "Mended"), _row("t-1", "Fixed")])

    result = _loader().load_records(path)

    assert result.rejected == 1
    assert [record.id for record in result.records] == ["t-1"]


@pytest.mark.parametrize("enough", [True, False])
def test_skipped_rows_are_reported_for_the_whole_file(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, enough: bool
) -> None:
    fixed = 30 if enough else 29
    bad = [_row("k-1", "Mended", "Kettle"), _row("", category="Toaster"), _row("m-1", "Mended", "Microwave")]
    path = _write(tmp_path, [*_rows(fixed=fixed), *bad])

    assert _cli().main(["lamp"], data_path=path) == 0

    expected = _odds("lamp", (30, 0, 0), (100, 0, 0), 0, 30, 3) if enough else _not_enough(29, 0, 29, 3)
    assert capsys.readouterr().out == expected


def test_valid_rows_for_other_products_and_extra_columns_are_loaded(tmp_path: Path) -> None:
    rows = [_row("m-1", category="Microwave", extra="x"), _row("l-1", "Repairable", extra="y")]
    path = _write(tmp_path, rows, columns=[*COLUMNS, "extra"])
    loader = _loader()

    result = loader.load_records(path)

    assert result.rejected == 0
    assert isinstance(result.records, tuple)
    assert [record.product_category for record in result.records] == ["Microwave", "Lamp"]
    assert result.records[1].status is loader.RepairStatus("Repairable")


def test_repair_status_has_exactly_the_four_values() -> None:
    values = {status.value for status in _loader().RepairStatus}

    assert values == {"Fixed", "Repairable", "End of life", "Unknown"}


# --- Check 7: unusable files ---


def _assert_unusable(capsys: pytest.CaptureFixture[str], path: Path, expected: Sequence[str]) -> None:
    code = _cli().main(["lamp"], data_path=path)

    captured = capsys.readouterr()
    assert code == 1
    assert captured.out == ""
    assert captured.err.isascii()
    for text in expected:
        assert text in captured.err
    loader = _loader()
    with pytest.raises(loader.DataError):
        loader.load_records(path)


def test_missing_file(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    _assert_unusable(capsys, tmp_path / "absent.csv", ["not found", "absent.csv"])


@pytest.mark.parametrize("column", ["id", "brand", "repair_status", "problem"])
def test_missing_column(capsys: pytest.CaptureFixture[str], tmp_path: Path, column: str) -> None:
    path = _write(tmp_path, _rows(fixed=2), columns=[name for name in COLUMNS if name != column])

    _assert_unusable(capsys, path, ["missing column", column])


def test_file_that_is_not_utf8(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    rows = [*_rows(fixed=30), _row("t-latin", problem="d\u00e9fectueux")]
    path = _write(tmp_path, rows, encoding="latin-1")

    _assert_unusable(capsys, path, ["UTF-8"])


# --- Check 8: non-English text ---


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_non_english_text_loads_unchanged(tmp_path: Path, encoding: str) -> None:
    problems = [
        "L'interrupteur est cass\u00e9, c\u00e2ble ab\u00eem\u00e9",
        "Die L\u00fcftung ist au\u00dfer Betrieb",
        "\u017bar\u00f3wka si\u0119 przepala, z\u0142y w\u0142\u0105cznik",
        "\u041d\u0435 \u0432\u043a\u043b\u044e\u0447\u0430\u0435\u0442\u0441\u044f",
    ]
    rows = [_row(f"t-{number}", problem=problem) for number, problem in enumerate(problems)]
    path = _write(tmp_path, rows, encoding=encoding)

    result = _loader().load_records(path)

    assert result.rejected == 0
    assert [record.id for record in result.records] == [row["id"] for row in rows]
    assert [record.problem for record in result.records] == problems


# --- The packaged sample (checks 2, 8, 10) ---


def test_packaged_sample_loads_without_rejections() -> None:
    result = _loader().load_records(SAMPLE)

    assert len(result.records) == 204
    assert result.rejected == 0
    assert {record.product_category for record in result.records} == set(CATEGORIES.values())
    assert any(not record.problem.isascii() for record in result.records)


def test_packaged_sample_is_clearly_made_up() -> None:
    _loader()  # the sample belongs to the feature, so report its absence the same way as the other tests
    with SAMPLE.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = list(reader.fieldnames or [])
        rows = list(reader)

    assert sorted(columns) == sorted(COLUMNS)
    assert len(rows) == 204
    assert all(row["id"].startswith("sample-") for row in rows)
    assert {row["data_provider"] for row in rows} == {"Sample"}
    assert {row["group_identifier"] for row in rows} == {"Sample"}
    assert sum(row["country"] == "GBR" for row in rows) == 198
    assert sum(row["country"] != "GBR" for row in rows) == 6


# --- The real command and check 10: no network ---


@pytest.mark.parametrize(
    ("item", "code", "stdout_start", "stderr_part"),
    [("lamp", 0, "Lamp\nFixed: 24 of 40 (60%)\n", ""), ("microwave", 2, "", "dangerous")],
)
def test_python_dash_m_runs_the_tool(tmp_path: Path, item: str, code: int, stdout_start: str, stderr_part: str) -> None:
    done = subprocess.run(
        [sys.executable, "-m", "fix_or_bin", item],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=60,
    )

    assert done.returncode == code, done.stderr
    assert done.stdout.startswith(stdout_start)
    assert bool(done.stdout) == bool(stdout_start)
    assert stderr_part in done.stderr


def test_runs_without_network(capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[str] = []

    def blocked(*args: object, **kwargs: object) -> NoReturn:
        attempts.append("network")
        raise OSError("network is blocked in this test")

    monkeypatch.setattr(socket.socket, "__init__", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    monkeypatch.setattr(socket, "getaddrinfo", blocked)

    assert _cli().main(["lamp"]) == 0
    assert "Fixed: 24 of 40 (60%)" in capsys.readouterr().out
    assert attempts == []


# --- Check 11: the GitHub workflow (already in place before the feature) ---


def test_workflow_runs_the_four_checks_on_pull_requests() -> None:
    text = WORKFLOW.read_text(encoding="utf-8")

    assert "pull_request" in text
    for command in (
        "python -m ruff format --check .",
        "python -m ruff check .",
        "python -m mypy src",
        "python -m pytest --cov=src --cov-fail-under=80",
    ):
        assert command in text
