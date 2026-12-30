import logging
from pathlib import Path

import pytest

from fix_or_bin.config import CSV_FIELD_LIMIT
from fix_or_bin.loader import Barrier, DataError, RowValidator, load_records

HEADER = (
    "id,data_provider,country,partner_product_category,product_category,product_category_id,brand,"
    "year_of_manufacture,product_age,repair_status,repair_barrier_if_end_of_life,group_identifier,"
    "event_date,problem"
)


def _line(row_id: str = "a", status: str = "Fixed", problem: str = "broken", barrier: str = "") -> str:
    return f"{row_id},T,GBR,,Lamp,,,,,{status},{barrier},T,2024-03-15,{problem}"


def _file(directory: Path, *lines: str) -> Path:
    path = directory / "records.csv"
    path.write_text("".join(f"{line}\n" for line in lines), encoding="utf-8", newline="")
    return path


@pytest.mark.parametrize(
    "bad_line",
    [_line(problem="x" * (CSV_FIELD_LIMIT + 1)), _line(problem='"never closed'), _line(problem='"a"b')],
    ids=["huge field", "unterminated quote", "text after quote"],
)
def test_broken_csv_is_a_data_error(tmp_path: Path, bad_line: str) -> None:
    path = _file(tmp_path, HEADER, bad_line, _line("b"))

    with pytest.raises(DataError, match="not readable CSV"):
        load_records(path)


def test_directory_is_a_data_error(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="cannot read"):
        load_records(tmp_path)


def test_unreadable_file_is_a_data_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError("denied")

    monkeypatch.setattr(Path, "open", denied)

    with pytest.raises(DataError, match="cannot read"):
        load_records(tmp_path / "records.csv")


def test_empty_file_is_missing_its_columns(tmp_path: Path) -> None:
    with pytest.raises(DataError, match="missing columns: id, data_provider"):
        load_records(_file(tmp_path))


def test_blank_lines_and_multiline_fields_keep_line_numbers(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    # Lines: 1 blank, 2 header, 3-4 one record, 5 blank, 6-7 the bad record.
    path = _file(tmp_path, "", HEADER, _line(problem='"two\nlines"'), "", _line("b", "Mended", '"two\nlines"'))

    result = load_records(path)

    assert [record.problem for record in result.records] == ["two\nlines"]
    assert result.rejected == 1
    assert "line 6: unknown repair_status" in caplog.messages


@pytest.mark.parametrize("row_id", ["   ", ""])
def test_id_of_only_spaces_is_empty(tmp_path: Path, row_id: str) -> None:
    assert load_records(_file(tmp_path, HEADER, _line(row_id))).rejected == 1


def test_clean_file_logs_no_warnings(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    load_records(_file(tmp_path, HEADER, _line()))

    assert [record for record in caplog.records if record.levelno >= logging.WARNING] == []


@pytest.mark.parametrize("column", ["repair_status", "product_category", "extra"])
def test_repeated_column_is_a_data_error(tmp_path: Path, column: str) -> None:
    header = f"{HEADER},extra,{column}"
    path = _file(tmp_path, header, f"{_line()},x,End of life")

    with pytest.raises(DataError, match=f"repeated column.*{column}"):
        load_records(path)


@pytest.mark.parametrize("status", ["fixed", " Fixed"])
def test_repair_status_must_match_exactly(tmp_path: Path, status: str) -> None:
    result = load_records(_file(tmp_path, HEADER, _line(status=status)))

    assert (result.records, result.rejected) == ((), 1)


def test_cannot_read_gives_the_system_reason_without_the_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "records.csv"

    def denied(*args: object, **kwargs: object) -> None:
        raise PermissionError(13, "Permission denied", str(path))

    monkeypatch.setattr(Path, "open", denied)

    with pytest.raises(DataError) as raised:
        load_records(path)

    assert str(raised.value) == "cannot read records.csv: Permission denied"


@pytest.mark.parametrize("status", ["Fixed", "Repairable", "Unknown"])
def test_reason_on_another_outcome_is_dropped_silently(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, status: str
) -> None:
    caplog.set_level(logging.DEBUG)

    result = load_records(_file(tmp_path, HEADER, _line(status=status, barrier="anything")))

    assert [record.barrier for record in result.records] == [None]
    assert caplog.records == []


def test_other_reason_in_the_data_is_not_unrecognised(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)

    result = load_records(_file(tmp_path, HEADER, _line(status="End of life", barrier="Other reason")))

    assert [record.barrier for record in result.records] == [Barrier.OTHER]
    assert caplog.records == []


def test_rejected_rows_are_not_counted_as_unrecognised(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    line = _line(status="End of life", barrier="odd")

    load_records(_file(tmp_path, HEADER, line, line))

    assert [message for message in caplog.messages if "unrecognised" in message] == [
        "unrecognised repair_barrier_if_end_of_life, counted as Other reason: 1"
    ]


def test_row_validator_logs_nothing_itself(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    validator = RowValidator(HEADER.split(","), "records.csv")

    record = validator.to_record(_line(status="End of life", barrier="odd").split(","), set())

    assert (record.barrier, validator.unrecognised_barriers) == (Barrier.OTHER, 1)
    assert caplog.records == []
