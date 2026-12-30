"""Record ids and the diagnosis given when the record count is wrong. All data is made up."""

import csv
import hashlib
import io
from collections.abc import Callable
from pathlib import Path

import pytest

from fix_or_bin.config import Source
from fix_or_bin.loader import REQUIRED_COLUMNS
from fix_or_bin.prepare import main
from fix_or_bin.split import Outputs, PrepareError, count_record_starts, split_source

_OLD = "2024-03-15"
_HELD = "2025-08-01"


def _row(record_id: str, event_date: str = _OLD, problem: str = "made up") -> list[str]:
    values = dict.fromkeys(REQUIRED_COLUMNS, "")
    values |= {"id": record_id, "event_date": event_date, "problem": problem}
    values |= {"product_category": "Lamp", "repair_status": "Fixed", "country": "GBR"}
    return [values[name] for name in REQUIRED_COLUMNS]


def _csv(rows: list[list[str]], columns: tuple[str, ...] = REQUIRED_COLUMNS) -> bytes:
    text = io.StringIO()
    writer = csv.writer(text)
    writer.writerow(columns)
    writer.writerows(rows)
    return text.getvalue().encode("utf-8")


def _source(content: bytes, records: int) -> Source:
    digest = hashlib.sha256(content).hexdigest()
    return Source("https://example.invalid/a.csv", "a.csv", digest, len(content), records)


def _fetcher(content: bytes) -> Callable[[str, Path], None]:
    def fetch(url: str, destination: Path) -> None:
        destination.write_bytes(content)

    return fetch


def _error(folder: Path, content: bytes, records: int = 999_999) -> str:
    download = folder / "download.csv"
    download.write_bytes(content)
    outputs = Outputs(*(folder / name for name in ("held", "held.meta", "rejected", "older", "older.meta")))
    with pytest.raises(PrepareError) as raised:
        split_source(download, _source(content, records), outputs)
    return str(raised.value)


@pytest.mark.parametrize(
    "record_id", ["abc-123", "abc_123", "Ab_cd-123", "ABC-1", "abc_de_1", "abc123", "E18", "abc_-1"]
)
@pytest.mark.parametrize("quote", ["", '"'])
def test_accepted_id_styles_are_counted(tmp_path: Path, record_id: str, quote: str) -> None:
    path = tmp_path / "file.csv"
    path.write_bytes(f"\ufeffid,x\r\n{quote}{record_id}{quote},a\r\n".encode())

    expected = 0 if record_id in ("abc123", "E18", "abc_-1") else 1
    assert count_record_starts(path) == expected


def test_long_text_that_almost_looks_like_an_id_is_counted_quickly(tmp_path: Path) -> None:
    path = tmp_path / "file.csv"
    path.write_bytes(b"a_" * 500_000 + b"\n" + b"a" * 1_000_000 + b"\n")

    assert count_record_starts(path) == 0


def test_underscore_ids_are_prepared(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    categories = ("Lamp", "Vacuum", "Laptop", "Toaster", "Kettle")
    rows = [_row(f"abc_{number}") for number in range(len(categories))]
    for row, category in zip(rows, categories, strict=True):
        row[REQUIRED_COLUMNS.index("product_category")] = category
    content = _csv(rows)
    monkeypatch.setenv("FIX_OR_BIN_DATA", str(tmp_path / "data" / "repairs.csv"))

    code = main(
        [str(tmp_path / "held")],
        source=_source(content, len(rows)),
        fetch=_fetcher(content),
    )

    assert code == 0


def test_a_wrong_count_gives_the_column_and_the_common_shapes(tmp_path: Path) -> None:
    ids = ["12/xyz"] * 3 + ["q.q:7 k"] * 2 + ["\u00e9\u00df#\t5"] + ["zz"]

    message = _error(tmp_path, _csv([_row(record_id) for record_id in ids]))

    assert "expected 999999, found 0" in message
    assert "Nothing was saved; report this to the developers." in message
    assert "id column is number 1" in message
    assert '"9/a" (3), "a.a:9 a" (2), "a??9" (1), "a" (1).' in message


def test_the_column_position_and_long_shapes(tmp_path: Path) -> None:
    columns = ("extra", *REQUIRED_COLUMNS)
    rows = [["", *_row("q-" * 30)]]

    message = _error(tmp_path, _csv(rows, columns))

    assert "id column is number 2" in message
    assert f'"{"a-" * 10}" (1)' in message


def test_a_wrong_count_never_shows_ids_or_held_back_rows(tmp_path: Path) -> None:
    rows = [_row("qqq/111"), _row("jjj::::222", _HELD), _row("www.....3", "2026-01-01")]
    rows += [_row("kkk 4", "not a date"), _row("vvv#5", "2025-02-30"), _row("yyy:6", "20240315")]
    short = _row("zzz//////7")[:-1]

    message = _error(tmp_path, _csv([*rows, short]))

    assert message.endswith('Common id shapes: "a/9" (1). The CSV reader found 7 records.')
    for hidden in ("qqq", "jjj", "111", "222", "::::", ".....", "a 9", "a?9", "a:9", "//"):
        assert hidden not in message


def test_the_day_before_the_split_is_used(tmp_path: Path) -> None:
    message = _error(tmp_path, _csv([_row("1", "2025-07-31")]))

    assert 'Common id shapes: "9" (1).' in message


def test_a_problem_line_starting_with_an_error_code_is_not_a_record(tmp_path: Path) -> None:
    content = _csv([_row("abc_1", problem="made up\r\nE18, the pump stopped")])
    path = tmp_path / "file.csv"
    path.write_bytes(content)

    assert count_record_starts(path) == 1
    # The made-up UK records cover only lamps, so a later check still stops the run.
    message = _error(tmp_path, content, records=1)
    assert "merged" not in message
    assert "no UK records" in message


def test_up_to_ten_shapes_are_shown(tmp_path: Path) -> None:
    ids = ["1" + "." * dots for dots in range(11) for _ in range(11 - dots)]

    message = _error(tmp_path, _csv([_row(record_id) for record_id in ids]))

    assert '"9........." (2).' in message
    assert message.count('" (') == 10


@pytest.mark.parametrize(
    ("rows", "columns"),
    [([_row("abc_1", _HELD)], REQUIRED_COLUMNS), ([["x"]], ("other",))],
    ids=["only held back", "no id column"],
)
def test_the_total_is_given_without_shapes(tmp_path: Path, rows: list[list[str]], columns: tuple[str, ...]) -> None:
    assert _error(tmp_path, _csv(rows, columns)).endswith("The CSV reader found 1 records.")


def test_no_older_rows_means_no_shapes(tmp_path: Path) -> None:
    message = _error(tmp_path, _csv([_row("abc-1", _HELD)]))

    assert "no id shapes" in message


@pytest.mark.parametrize("missing", ["id", "event_date"])
def test_a_missing_column_is_said_briefly(tmp_path: Path, missing: str) -> None:
    columns = tuple(name for name in REQUIRED_COLUMNS if name != missing)

    message = _error(tmp_path, _csv([], columns))

    assert "report this to the developers. There is no id or event_date column" in message


@pytest.mark.parametrize("content", [b"\xff\xfe\n", b'id,event_date\n"secret,2024-01-01\n'])
def test_an_unreadable_file_is_said_briefly(tmp_path: Path, content: bytes) -> None:
    message = _error(tmp_path, content)

    assert "expected 999999, found 0" in message
    assert "could not be read" in message
    assert "secret" not in message


def test_an_empty_file_is_a_count_error(tmp_path: Path) -> None:
    assert "There is no id or event_date column" in _error(tmp_path, b"")


@pytest.mark.parametrize("record_id", ["abc_2", "abc-2", "Ab_cd-2"])
def test_a_merged_record_is_still_caught(tmp_path: Path, record_id: str) -> None:
    content = _csv([_row("abc_1", problem=f"made up\r\n{record_id},more")])

    assert "merged" in _error(tmp_path, content, records=2)


def test_a_wrong_count_exits_with_code_1(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    content = _csv([_row("12/xyz")])
    monkeypatch.setenv("FIX_OR_BIN_DATA", str(tmp_path / "data" / "repairs.csv"))

    code = main(
        [str(tmp_path / "held")],
        source=_source(content, 1),
        fetch=_fetcher(content),
    )

    assert code == 1
    assert '"9/a" (1)' in capsys.readouterr().err
    assert not (tmp_path / "data" / "repairs.csv").exists()
