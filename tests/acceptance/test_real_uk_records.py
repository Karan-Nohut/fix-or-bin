"""Acceptance tests for slice 1.2 (docs/plans/slice-1.2.md). Only the public interface is used.

Every record here is made up. Nothing may use the network.
"""

import builtins
import contextlib
import csv
import dataclasses
import errno
import hashlib
import importlib
import io
import json
import logging
import os
import re
import runpy
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any, NoReturn

import pytest
from test_first_odds import COLUMNS, ITEMS, ROOT, _cli, _loader, _row, _write

SECRET = "PRIVATE-ROW-TEXT"
# Distinctive, so that its appearance in a message can be detected.
HELD = "private-held-folder"
OUTPUTS = ("held_back.csv", "held_back.meta.json", "rejected.csv")
ALL_COLUMNS = (*COLUMNS, "extra_column")
# Older UK records per item. All differ, so a count cannot be matched by accident.
UK_OLDER = {"lamp": 31, "vacuum": 32, "laptop": 33, "toaster": 34, "kettle": 35}
HELD_DATES = ("2025-08-01", "2026-03-17", "2026-07-31")
REAL_LINES = [
    "Volunteers did these repairs, so your own result may differ.",
    "Data: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0. Filtered to UK records by Fix or Bin.",
]

Rows = list[dict[str, str]]


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def attempted(*args: object, **kwargs: object) -> NoReturn:
        # pytest.fail is not an Exception, so code that handles OSError cannot swallow it.
        pytest.fail("a test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", attempted)
    monkeypatch.setattr(socket.socket, "connect_ex", attempted)
    monkeypatch.setattr(socket, "create_connection", attempted)
    monkeypatch.setattr(socket, "getaddrinfo", attempted)


def _config() -> ModuleType:
    return importlib.import_module("fix_or_bin.config")


def _prepare() -> ModuleType:
    return importlib.import_module("fix_or_bin.prepare")


# --- Made-up records and a fake source ---


def _record(row_id: str, status: str = "Fixed", category: str = "Lamp", **fields: str) -> dict[str, str]:
    values = {"brand": SECRET, "partner_product_category": SECRET, "problem": SECRET, "extra_column": SECRET}
    return _row(row_id, status, category, **{**values, **fields})


def _older_uk(skip: tuple[str, ...] = ()) -> Rows:
    rows: Rows = []
    for item, count in UK_OLDER.items():
        if item in skip:
            continue
        statuses = ["Fixed"] * (count - 11) + ["Repairable"] * 6 + ["End of life"] * 5
        rows += [_record(f"{item[:3]}-{100 + n}", status, item.capitalize()) for n, status in enumerate(statuses)]
    return rows


def _held() -> Rows:
    return [
        _record(
            f"hbk-{900 + n}",
            "End of life",
            ITEMS[n % len(ITEMS)].capitalize(),
            event_date=HELD_DATES[n % len(HELD_DATES)],
            country="DEU" if n % 4 == 0 else "GBR",
        )
        for n in range(23)
    ]


def _source_rows(skip: tuple[str, ...] = ()) -> Rows:
    microwaves = [_record(f"mic-{100 + n}", category="Microwave") for n in range(10)]
    foreign = [_record(f"for-{100 + n}", country="FRA") for n in range(100)]
    return [*_older_uk(skip), *microwaves, *foreign, *_held()]


def _bad_rows(statuses: int, dates: int = 0) -> Rows:
    bad = [_record(f"bad-{100 + n}", f"{SECRET}-status", event_date="2026-03-17") for n in range(statuses)]
    return bad + [_record(f"bad-{200 + n}", event_date="2023-02-29") for n in range(dates)]


def _csv(rows: Rows, quoting: int = csv.QUOTE_MINIMAL, newline: str = "\r\n", encoding: str = "utf-8") -> bytes:
    text = io.StringIO()
    writer = csv.DictWriter(text, ALL_COLUMNS, quoting=quoting, lineterminator=newline)  # type: ignore[arg-type]
    writer.writeheader()
    writer.writerows(rows)
    return text.getvalue().encode(encoding)


@dataclasses.dataclass
class _Fake:
    """A source file in tmp_path, the Source that describes it, and a fetch that copies it."""

    directory: Path
    data: bytes
    records: int
    size_error: int = 0
    sha256: str | None = None
    fails: bool = False
    calls: list[tuple[str, Path]] = dataclasses.field(default_factory=list)
    folder: Path = Path()

    @property
    def source(self) -> Any:  # noqa: ANN401
        return _config().Source(
            url="https://example.invalid/fake.csv",
            file_name="fake.csv",
            sha256=self.sha256 or hashlib.sha256(self.data).hexdigest(),
            size=len(self.data) + self.size_error,
            records=self.records,
        )

    def fetch(self, url: str, destination: Path) -> None:
        assert not destination.exists(), "a leftover download must be deleted first"
        assert destination == self.folder / "download.partial", "the download belongs in the held-back folder"
        assert not destination.resolve().is_relative_to(ROOT)
        self.calls.append((url, destination))
        beside_prepared = _files(_prepared().parent)
        destination.write_bytes(self.data[: len(self.data) // 2] if self.fails else self.data)
        assert _files(_prepared().parent) == beside_prepared, "nothing from the source may go beside the prepared file"
        if self.fails:
            raise OSError("connection lost")

    def run(self, *argv: str) -> int:
        folder = argv or (str(self.directory / HELD),)
        self.folder = Path(folder[0])
        return int(_prepare().main(list(folder), source=self.source, fetch=self.fetch))


def _fake(directory: Path, rows: Rows, extra: int = 0, **options: Any) -> _Fake:  # noqa: ANN401
    return _Fake(directory, _csv(rows), len(rows) + extra, **options)


def _prepared() -> Path:
    return Path(os.environ["FIX_OR_BIN_DATA"])


def _companion() -> Path:
    return _prepared().with_suffix(".meta.json")


def _put_older_files() -> None:
    _prepared().parent.mkdir(parents=True, exist_ok=True)
    _prepared().write_bytes(b"older prepared file\n")
    _companion().write_bytes(b"older companion\n")


def _files(directory: Path) -> dict[Path, bytes]:
    return {path.relative_to(directory): path.read_bytes() for path in directory.rglob("*") if path.is_file()}


def _read(path: Path) -> tuple[list[str], Rows]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader.fieldnames or []), list(reader)


def _assert_quiet(*texts: str) -> None:
    for text in texts:
        for private in (SECRET, "hbk-", "2026-03-17", "2026-07-31"):
            assert private not in text


def _assert_fails(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    run: Callable[[], int],
    code: int,
    expected: str | tuple[str, ...],
) -> None:
    caplog.set_level(logging.DEBUG)

    assert run() == code

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip()
    assert captured.err.isascii()
    for text in (expected,) if isinstance(expected, str) else expected:
        pattern = rf"\b{text}\b" if text.isdigit() else re.escape(text.lower())
        assert re.search(pattern, captured.err.lower()), f"stderr lacks {text!r}: {captured.err}"
    _assert_quiet(captured.err, caplog.text)


# --- Settings and loader ---


def test_source_and_split_date_are_in_config() -> None:
    config = _config()
    source = config.SOURCE

    assert isinstance(source, config.Source)
    assert source.file_name == "OpenRepairData_v0.3_aggregate_202607_eee.csv"
    assert source.url.startswith("https://")
    assert "d1b2ab5a7b05c96645f5d4afec7951fc912639e1" in source.url
    assert source.url.endswith(source.file_name)
    assert source.sha256 == "c1362071b53405619e1fa89f8a0b6d0c6ebdfec71b6002e3458223654a29a157"
    assert (source.size, source.records) == (80_391_622, 416_282)
    assert date(2025, 8, 1) == config.HELD_BACK_FROM
    with pytest.raises(dataclasses.FrozenInstanceError):
        source.records = 1


def test_prepared_path_comes_from_the_environment_or_the_project(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = _config()
    monkeypatch.setenv("FIX_OR_BIN_DATA", str(tmp_path / "other.csv"))
    assert config.prepared_path() == tmp_path / "other.csv"

    monkeypatch.delenv("FIX_OR_BIN_DATA")
    assert config.PROJECT_ROOT.resolve() == ROOT
    assert config.prepared_path() == config.PROJECT_ROOT / "data" / "repairs.csv"


def test_loaded_records_have_country_and_date(tmp_path: Path) -> None:
    path = _write(tmp_path, [_row("abc-123", country="DEU", event_date="2025-07-31")])

    (record,) = _loader().load_records(path).records

    assert (record.country, record.event_date) == ("DEU", date(2025, 7, 31))


# --- Check 2: only GBR records count ---


@pytest.mark.parametrize("country", ["DEU", "FRA", "USA", ""])
def test_records_from_another_country_change_nothing(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, country: str
) -> None:
    uk = [_row(f"abc-{n}") for n in range(30)]
    other = [_row(f"xyz-{n}", "End of life", country=country) for n in range(40)]
    cli = _cli()
    assert cli.main(["lamp"], data_path=_write(tmp_path, uk)) == 0
    uk_only = capsys.readouterr().out

    assert cli.main(["lamp"], data_path=_write(tmp_path, [*uk, *other])) == 0

    assert capsys.readouterr().out == uk_only
    assert "Fixed: 30 of 30 (100%)" in uk_only


# --- Checks 8, 9, 10: showing odds ---


def _put_prepared(rows: Rows, records: int | None = None) -> None:
    _prepared().parent.mkdir(parents=True, exist_ok=True)
    _prepared().write_bytes(_csv(rows))
    meta = {"records": len(rows) if records is None else records, "source_sha256": "0" * 64}
    _companion().write_text(json.dumps(meta), encoding="utf-8")


def _real_odds() -> str:
    lines = [
        "Lamp",
        "Fixed: 20 of 31 (65%)",
        "Repairable, but not fixed: 6 of 31 (19%)",
        "End of life: 5 of 31 (16%)",
        "Unknown outcome: 0 (left out of the percentages)",
        "Why end-of-life items could not be repaired: not enough data (0 reasons recorded, at least 30 needed).",
        "Based on 31 UK repair records from community repair events, up to 31 July 2025.",
        *REAL_LINES,
    ]
    return "\n".join(lines) + "\n"


@pytest.mark.parametrize("given_path", [False, True])
def test_prepared_file_is_used_with_the_real_wording(
    capsys: pytest.CaptureFixture[str], tmp_path: Path, given_path: bool
) -> None:
    _put_prepared([*_older_uk(), _record("for-1", country="DEU")])
    cli = _cli()

    code = cli.main(["lamp"], data_path=tmp_path / "absent.csv") if given_path else cli.main(["lamp"])

    out = capsys.readouterr().out
    assert code == 0
    assert out == _real_odds()
    assert out.isascii()
    assert "sample" not in out.lower()


def test_real_data_still_needs_30_known_outcomes(capsys: pytest.CaptureFixture[str]) -> None:
    _put_prepared([_record(f"abc-{n}") for n in range(29)])

    assert _cli().main(["lamp"]) == 0

    lines = [
        "Lamp",
        "Not enough data: 29 repairs with a known outcome, at least 30 needed.",
        "Unknown outcome: 0",
        "Based on 29 UK repair records from community repair events, up to 31 July 2025.",
        *REAL_LINES,
    ]
    assert capsys.readouterr().out == "\n".join(lines) + "\n"


@pytest.mark.parametrize("companion_left_over", [False, True])
def test_without_a_prepared_file_the_sample_is_labelled_as_sample(
    capsys: pytest.CaptureFixture[str], companion_left_over: bool
) -> None:
    config = _config()
    assert not config.prepared_path().exists()
    if companion_left_over:
        _companion().parent.mkdir(parents=True)
        _companion().write_text("{}", encoding="utf-8")

    assert _cli().main(["lamp"]) == 0

    out = capsys.readouterr().out
    assert "Based on 44 repair records: sample data, made up for testing, not real repairs." in out
    assert "UK repair records" not in out
    assert "Filtered to UK" not in out


GOOD = [_record(f"abc-{n}") for n in range(40)]


def _companion_text(text: bytes) -> Callable[[], object]:
    return lambda: _companion().write_bytes(text)


def _companion_is_a_folder() -> None:
    _companion().unlink()
    _companion().mkdir()


def _append(data: bytes) -> Callable[[], object]:
    return lambda: _prepared().write_bytes(_prepared().read_bytes() + data)


DAMAGE: dict[str, Callable[[], object]] = {
    "companion missing": lambda: _companion().unlink(),
    "companion is a folder": _companion_is_a_folder,
    "companion empty": _companion_text(b""),
    "companion not JSON": _companion_text(b"{records: 40"),
    "companion not UTF-8": _companion_text(b"\xff\xfe\x00"),
    "companion not an object": _companion_text(b"[40]"),
    "companion without records": _companion_text(b'{"source_sha256": "0"}'),
    "companion records not a number": _companion_text(b'{"records": "40", "source_sha256": "0"}'),
    "too few records": lambda: _put_prepared(GOOD[:-1], records=40),
    "too many records": lambda: _put_prepared([*GOOD, _record("abc-99")], records=40),
    "rejected row": lambda: _put_prepared([*GOOD, *_bad_rows(1)], records=40),
    "rejected row, total matches": lambda: _put_prepared([*GOOD, *_bad_rows(1)]),
    "record dated 1 August 2025": lambda: _put_prepared([*GOOD, _record("abc-99", event_date="2025-08-01")]),
    "later record, another country": lambda: _put_prepared(
        [*GOOD, _record("abc-99", event_date="2026-07-31", country="DEU")]
    ),
    "empty file": lambda: _prepared().write_bytes(b""),
    "missing column": lambda: _prepared().write_bytes(f"id,problem\nabc-1,{SECRET}\n".encode()),
    "unclosed quote": _append(f'abc-99,"{SECRET}'.encode()),
    "not UTF-8": _append(f"abc-99,{SECRET} caf\u00e9\r\n".encode("latin-1")),
}


@pytest.mark.parametrize("damage", DAMAGE.values(), ids=DAMAGE.keys())
def test_damaged_prepared_file_stops_with_an_error(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, damage: Callable[[], object]
) -> None:
    cli = _cli()
    _put_prepared(GOOD)
    damage()

    _assert_fails(capsys, caplog, lambda: cli.main(["lamp"]), 1, "damaged")
    # The first call consumed the output, so run again for the second required word.
    _assert_fails(capsys, caplog, lambda: cli.main(["lamp"]), 1, "prepare")


# --- Preparing data: success ---


@pytest.mark.parametrize("leftover", [False, True])
def test_success_reports_counts_only_and_deletes_the_download(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, tmp_path: Path, leftover: bool
) -> None:
    fake = _fake(tmp_path, [*_source_rows(), *_bad_rows(statuses=2, dates=1)])
    partial = tmp_path / HELD / "download.partial"
    if leftover:
        partial.parent.mkdir(parents=True)
        partial.write_text("left by a killed run", encoding="utf-8")
    caplog.set_level(logging.DEBUG)

    assert fake.run() == 0

    captured = capsys.readouterr()
    assert fake.calls == [(fake.source.url, partial)]
    assert set(_files(_prepared().parent)) == {Path(_prepared().name), Path(_companion().name)}
    assert set(_files(tmp_path / HELD)) == {Path(name) for name in OUTPUTS}
    assert "download" in captured.err.lower(), "stderr must say that the download has started"
    assert captured.out.isascii()
    _assert_quiet(captured.out, captured.err, caplog.text)
    lines = captured.out.lower().splitlines()
    expected = [
        ("kept", 275),
        ("held", 23),
        ("rejected", 3),
        ("repair_status", 2),
        ("event_date", 1),
        *UK_OLDER.items(),
    ]
    for word, count in expected:
        assert any(word in line and re.search(rf"\b{count}\b", line) for line in lines), f"no line for {word} {count}"


def test_records_are_split_on_1_august_2025(tmp_path: Path) -> None:
    before = {"abc-1": "2012-01-01", "abc-2": "2025-07-31"}
    after = {"abc-3": "2025-08-01", "abc-4": "2026-07-31", "abc-5": "2027-02-01"}
    dated = [_record(row_id, event_date=day) for row_id, day in {**before, **after}.items()]
    foreign = [_record(f"for-{n}", country="DEU", event_date=day) for n, day in enumerate(("2025-07-31", "2025-08-01"))]

    assert _fake(tmp_path, [*_older_uk(), *dated, *foreign]).run() == 0
    assert _cli().main(["lamp"]) == 0, "a record dated 31 July 2025 is not damage"

    kept = {row["id"] for row in _read(_prepared())[1]}
    held = {row["id"] for row in _read(tmp_path / HELD / "held_back.csv")[1]}
    assert held == {*after, "for-1"}
    assert kept == {*before, "for-0", *(row["id"] for row in _older_uk())}


AWKWARD = [
    "a, b, and c",
    'she said "no"',
    '"',
    "first line\nsecond line",
    "windows\r\nline break",
    "see part\nabc-123 has no comma after it",
    "not at the start: abc-123, so not a record",
    "  spaces kept  ",
    "",
    "L'interrupteur est cass\u00e9, \u017bar\u00f3wka, \u041d\u0435, \u96fb\u6e90",
]


@pytest.mark.parametrize(
    ("quoting", "newline", "encoding"),
    [(csv.QUOTE_MINIMAL, "\r\n", "utf-8"), (csv.QUOTE_ALL, "\n", "utf-8"), (csv.QUOTE_MINIMAL, "\n", "utf-8-sig")],
    ids=["minimal quotes", "quoted ids", "byte-order mark"],
)
def test_both_files_keep_every_column_and_value(tmp_path: Path, quoting: int, newline: str, encoding: str) -> None:
    awkward = [
        _record(f"{prefix}-{n}", event_date=day, problem=text, brand=text, extra_column=text)
        for prefix, day in (("old", "2024-05-05"), ("new", "2025-09-09"))
        for n, text in enumerate(AWKWARD)
    ]
    rows = [*_older_uk(), *awkward]
    fake = _Fake(tmp_path, _csv(rows, quoting, newline, encoding), len(rows))

    assert fake.run() == 0

    for path, expected in (
        (_prepared(), [row for row in rows if row["event_date"] < "2025-08-01"]),
        (tmp_path / HELD / "held_back.csv", [row for row in rows if row["event_date"] >= "2025-08-01"]),
    ):
        header, written = _read(path)
        assert header == list(ALL_COLUMNS)
        assert sorted(written, key=lambda row: row["id"]) == sorted(expected, key=lambda row: row["id"])
    _assert_companions(fake, kept=len(_older_uk()) + len(AWKWARD), held=len(AWKWARD), rejected={})
    assert _lists(tmp_path / HELD / "rejected.csv") == [list(ALL_COLUMNS)]


def _lists(path: Path) -> list[list[str]]:
    """Every row as its fields, so that rows of the wrong length can be compared too."""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return [row for row in csv.reader(handle) if row]


def _assert_companions(fake: _Fake, kept: int, held: int, rejected: dict[str, int]) -> None:
    common = {"source_sha256": fake.source.sha256, "held_back_from": "2025-08-01"}
    held_back = fake.folder / "held_back.csv"
    held_meta = json.loads((fake.folder / "held_back.meta.json").read_text(encoding="utf-8"))
    assert held_meta == {**common, "records": held, "sha256": hashlib.sha256(held_back.read_bytes()).hexdigest()}
    meta = json.loads(_companion().read_text(encoding="utf-8"))
    reasons = meta.pop("rejected")
    assert meta == {**common, "records": kept, "sha256": hashlib.sha256(_prepared().read_bytes()).hexdigest()}
    # The reason wording is not part of the contract, only the column it names.
    assert len(reasons) == len(rejected)
    for column, count in rejected.items():
        assert [number for reason, number in reasons.items() if column in reason] == [count]


def test_every_source_row_ends_up_in_exactly_one_file(tmp_path: Path) -> None:
    filler = [_record(f"fil-{n}", country="DEU") for n in range(400)]
    rows = [*_source_rows(), *filler]
    awkward = 'commas, "quotes",\nline break, \u017bar\u00f3wka'
    bad = [
        _record("bad-100", "Mended", problem=awkward),
        _record("bad-101", event_date="2023-02-29"),
        _record("bad-102", category=""),
        _record("lam-100", problem="same id again"),
    ]
    wrong_length = f"bad-103,{SECRET},too few\r\nbad-104{',x' * len(ALL_COLUMNS)}\r\n".encode()
    data = _csv([*rows, *bad]) + wrong_length
    fake = _Fake(tmp_path, data, len(rows) + len(bad) + 2)

    assert fake.run() == 0

    source = tmp_path / "source-copy.csv"
    source.write_bytes(data)
    header, *source_rows = _lists(source)
    outputs = [_lists(path) for path in (_prepared(), fake.folder / "held_back.csv", fake.folder / "rejected.csv")]
    assert [output[0] for output in outputs] == [header] * 3
    assert sorted(row for output in outputs for row in output[1:]) == sorted(source_rows)
    assert sorted(outputs[2][1:]) == sorted(source_rows[len(rows) :])
    # One each for status, date, category and id, and two of the wrong length.
    meta = json.loads(_companion().read_text(encoding="utf-8"))
    assert sorted(meta["rejected"].values()) == [1, 1, 1, 1, 2]
    for path, output in zip((_prepared(), fake.folder / "held_back.csv"), outputs, strict=False):
        companion = path.with_suffix(".meta.json")
        written = json.loads(companion.read_text(encoding="utf-8"))
        assert (written["records"], written["sha256"]) == (
            len(output) - 1,
            hashlib.sha256(path.read_bytes()).hexdigest(),
        )


def test_a_very_long_problem_is_accepted(tmp_path: Path) -> None:
    long_text = "x" * 200_000
    extra = [_record("abc-1", problem=long_text), _record("abc-2", problem=long_text, event_date="2025-09-09")]
    fake = _fake(tmp_path, [*_source_rows(), *extra])

    assert fake.run() == 0

    # A new process, so that a limit raised while preparing cannot help the app.
    done = subprocess.run([sys.executable, "-m", "fix_or_bin", "lamp"], capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    assert "Based on 32 UK repair records" in done.stdout
    previous = csv.field_size_limit(1_000_000)
    try:
        for path, row_id in ((_prepared(), "abc-1"), (fake.folder / "held_back.csv", "abc-2")):
            assert [row["problem"] for row in _read(path)[1] if row["id"] == row_id] == [long_text]
    finally:
        csv.field_size_limit(previous)


def test_exactly_one_percent_rejected_is_allowed(tmp_path: Path) -> None:
    good = [_record(f"abc-{n}", category=item.capitalize()) for n, item in enumerate(ITEMS)]
    good += [_record(f"for-{n}", country="DEU") for n in range(193)]

    assert _fake(tmp_path, [*good, *_bad_rows(2)]).run() == 0
    assert len(_read(_prepared())[1]) == 198


def test_prepare_then_show_the_odds(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    assert _fake(tmp_path, _source_rows()).run() == 0
    capsys.readouterr()

    assert _cli().main(["lamp"]) == 0
    assert capsys.readouterr().out == _real_odds()

    done = subprocess.run(
        [sys.executable, "-m", "fix_or_bin", "lamp"], cwd=tmp_path, capture_output=True, text=True, timeout=60
    )
    assert (done.returncode, done.stdout) == (0, _real_odds()), done.stderr


# --- Exit code 2: refused before anything is downloaded ---


def _never_fetch(url: str, destination: Path) -> NoReturn:
    pytest.fail("fetch must not be called")


def _refused(*argv: str) -> Callable[[], int]:
    return lambda: int(_prepare().main(list(argv), fetch=_never_fetch))


@pytest.mark.parametrize("count", [0, 2, 3])
def test_needs_exactly_one_folder(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, tmp_path: Path, count: int
) -> None:
    _put_older_files()
    before = _files(tmp_path)
    argv = [str(tmp_path / f"held{n}") for n in range(count)]

    _assert_fails(capsys, caplog, _refused(*argv), 2, "held-back folder")
    assert _files(tmp_path) == before


INSIDE: dict[str, Callable[[Path], tuple[Path, str]]] = {
    "project itself": lambda tmp: (tmp, str(ROOT)),
    "data folder": lambda tmp: (tmp, str(ROOT / "data")),
    "dot": lambda tmp: (ROOT, "."),
    "relative": lambda tmp: (ROOT, "held"),
    "relative from a subfolder": lambda tmp: (ROOT / "docs", "../held"),
    "relative from outside": lambda tmp: (tmp, os.path.relpath(ROOT / "held", tmp)),
    "out and back in": lambda tmp: (tmp, os.path.join(str(ROOT.parent), "elsewhere", "..", ROOT.name, "held")),
}
if sys.platform == "win32":
    INSIDE["different capitals"] = lambda tmp: (tmp, str(ROOT / "held").swapcase())


@pytest.mark.parametrize("case", INSIDE.values(), ids=INSIDE.keys())
def test_folder_inside_the_project_is_refused(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    case: Callable[[Path], tuple[Path, str]],
) -> None:
    working_directory, folder = case(tmp_path)
    monkeypatch.chdir(working_directory)

    _assert_fails(capsys, caplog, _refused(folder), 2, "outside the project")


@pytest.mark.parametrize("name", OUTPUTS)
def test_existing_output_is_not_overwritten(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, tmp_path: Path, name: str
) -> None:
    _put_older_files()
    (tmp_path / HELD).mkdir()
    (tmp_path / HELD / name).write_text(f"hbk-1,{SECRET}\n", encoding="utf-8")
    before = _files(tmp_path)

    _assert_fails(capsys, caplog, _refused(str(tmp_path / HELD)), 2, "already exists")
    assert _files(tmp_path) == before


@pytest.mark.parametrize("marker_is_a_file", [False, True], ids=["repository", "worktree"])
@pytest.mark.parametrize("inside", [".", "new/held"])
def test_folder_inside_another_git_repository_is_refused(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    marker_is_a_file: bool,
    inside: str,
) -> None:
    repository = tmp_path / "repository"
    repository.mkdir()
    if marker_is_a_file:
        (repository / ".git").write_text("gitdir: elsewhere\n", encoding="utf-8")
    else:
        (repository / ".git").mkdir()
    before = _files(tmp_path)

    _assert_fails(capsys, caplog, _refused(str(repository / inside)), 2, "outside the project")
    assert _files(tmp_path) == before


def test_python_dash_m_prepare_runs_the_command(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    # Run in this process, so the network block still applies if the command wrongly starts a download.
    _prepare()
    monkeypatch.delitem(sys.modules, "fix_or_bin.prepare")
    monkeypatch.setattr(sys, "argv", ["prepare"])

    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("fix_or_bin.prepare", run_name="__main__")

    assert stopped.value.code == 2
    assert "held-back folder" in capsys.readouterr().err


# --- Checks 4, 5, 6: every failure leaves things as they were ---


def _embedded(line_start: str, field: str = "problem", row: int = -1, newline: str = "\n") -> Callable[[Path], _Fake]:
    def build(directory: Path) -> _Fake:
        rows = _source_rows()
        rows[row][field] = f"{SECRET}{newline}{line_start}{SECRET}"
        # The separate count sees a bare id on the extra line, so it has to agree for the next check to be reached.
        # A quoted id is written with doubled quotes, which the count does not see.
        return _fake(directory, rows, extra=0 if line_start.startswith('"') else 1)

    return build


def _stray_quote(directory: Path) -> _Fake:
    rows = _source_rows()
    rows[-2]["extra_column"], rows[-1]["extra_column"] = "OPENS", "CLOSES"
    data = _csv(rows).replace(b",OPENS\r\n", b',"OPENS\r\n').replace(b",CLOSES\r\n", b',CLOSES"\r\n')
    return _Fake(directory, data, len(rows))


def _tail(data: bytes) -> Callable[[Path], _Fake]:
    def build(directory: Path) -> _Fake:
        rows = _source_rows()
        return _Fake(directory, _csv(rows) + data, len(rows) + 1)

    return build


FAILURES: dict[str, tuple[Callable[[Path], _Fake], str | tuple[str, ...]]] = {
    "download fails": (lambda d: _fake(d, _source_rows(), fails=True), "download"),
    "wrong size": (lambda d: _fake(d, _source_rows(), size_error=1), "fingerprint"),
    "wrong fingerprint": (lambda d: _fake(d, _source_rows(), sha256="0" * 64), "fingerprint"),
    "one record missing": (lambda d: _fake(d, _source_rows(), extra=1), ("count", "298", "299")),
    "one record extra": (lambda d: _fake(d, _source_rows(), extra=-1), ("count", "297", "298")),
    "id that is not counted": (lambda d: _fake(d, [*_source_rows(), _record("noid")]), "count"),
    "row without id": (lambda d: _fake(d, [*_source_rows(), _record("")], extra=-1), ("add up", "298", "299")),
    "row the count misses": (
        lambda d: _fake(d, [*_source_rows(), _record("noid")], extra=-1),
        ("add up", "298", "299"),
    ),
    "merged, held-back row": (_embedded("abc-999,"), "merged"),
    "merged, older row": (_embedded("abc-999,", field="brand", row=0), "merged"),
    "merged, quoted id": (_embedded('"abc-999",'), "merged"),
    "merged, windows line break": (_embedded("abc-999,", newline="\r\n"), "merged"),
    "merged by stray quotes": (_stray_quote, "merged"),
    "over 1% rejected": (lambda d: _fake(d, [*_source_rows(), *_bad_rows(2, 2)]), "rejected"),
    **{f"no UK {item} records": ((lambda d, item=item: _fake(d, _source_rows(skip=(item,)))), item) for item in ITEMS},
    "no UK lamp or kettle records": (
        lambda d: _fake(d, _source_rows(skip=("lamp", "kettle"))),
        ("lamp", "kettle"),
    ),
    "unreadable CSV": (_tail(f'abc-998,"{SECRET}'.encode()), ""),
    "not UTF-8": (_tail(f"abc-998,{SECRET} caf\u00e9\r\n".encode("latin-1")), ""),
    "fingerprint before count": (lambda d: _fake(d, _source_rows(), extra=1, sha256="0" * 64), "fingerprint"),
    "count before rejected": (lambda d: _fake(d, [*_source_rows(), *_bad_rows(4)], extra=1), "count"),
    "rejected before missing item": (
        lambda d: _fake(d, [*_source_rows(skip=("lamp",)), *_bad_rows(4)]),
        "rejected",
    ),
}


@pytest.mark.parametrize(("build", "expected"), FAILURES.values(), ids=FAILURES.keys())
def test_failure_writes_nothing_and_keeps_the_older_file(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    build: Callable[[Path], _Fake],
    expected: str | tuple[str, ...],
) -> None:
    _put_older_files()
    fake = build(tmp_path)
    before = _files(tmp_path)

    _assert_fails(capsys, caplog, fake.run, 1, expected)
    # Equal snapshots also mean that download.partial and any temporary files are gone.
    assert _files(tmp_path) == before
    assert len(fake.calls) == 1


def test_leftover_download_is_deleted_even_when_the_download_fails(tmp_path: Path) -> None:
    _put_older_files()
    partial = tmp_path / HELD / "download.partial"
    partial.parent.mkdir()
    partial.write_text("left by a killed run", encoding="utf-8")

    assert _fake(tmp_path, _source_rows(), fails=True).run() == 1
    assert not partial.exists()


def _block_held_back_folder(directory: Path) -> str:
    (directory / "a-file").write_text("not a folder", encoding="utf-8")
    return str(directory / "a-file" / HELD)


def _block_prepared_file(directory: Path) -> str:
    _prepared().unlink()
    _prepared().mkdir()
    return str(directory / HELD)


def _block_companion(directory: Path) -> str:
    _companion().unlink()
    _companion().mkdir()
    return str(directory / HELD)


@pytest.mark.parametrize("block", [_block_held_back_folder, _block_prepared_file, _block_companion])
def test_output_that_cannot_be_written(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    block: Callable[[Path], str],
) -> None:
    _put_older_files()
    folder = block(tmp_path)
    fake = _fake(tmp_path, _source_rows())
    before = _files(tmp_path)

    _assert_fails(capsys, caplog, lambda: fake.run(folder), 1, "write")
    assert _files(tmp_path) == before


def _observe(
    monkeypatch: pytest.MonkeyPatch, names: tuple[str, ...], hook: Callable[[Callable[[], None]], None]
) -> None:
    """Route os functions through hook. Pathlib and shutil use these for renaming and deleting."""

    def observed(real: Callable[..., None]) -> Callable[..., None]:
        def wrapped(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
            hook(lambda: real(*args, **kwargs))

        return wrapped

    for name in names:
        monkeypatch.setattr(os, name, observed(getattr(os, name)))


RENAMES = ("replace", "rename")


def _rebuild(monkeypatch: pytest.MonkeyPatch, directory: Path) -> _Fake:
    """A new held-back folder, but older prepared files already in place."""
    directory.mkdir()
    monkeypatch.setenv("FIX_OR_BIN_DATA", str(directory / "data" / "repairs.csv"))
    _put_older_files()
    return _fake(directory, [*_source_rows(), *_bad_rows(1)])


def _count_renames(monkeypatch: pytest.MonkeyPatch, directory: Path) -> int:
    fake = _rebuild(monkeypatch, directory)
    count = 0

    def counting(rename: Callable[[], None]) -> None:
        nonlocal count
        count += 1
        rename()

    with monkeypatch.context() as patch:
        _observe(patch, RENAMES, counting)
        assert fake.run() == 0
    assert count >= len(OUTPUTS) + 2, "every output is renamed into place"
    return count


def _fail_at(number: int, error: BaseException, after: bool = False) -> Callable[[Callable[[], None]], None]:
    seen = 0

    def hook(rename: Callable[[], None]) -> None:
        nonlocal seen
        seen += 1
        if seen != number:
            rename()
            return
        if after:
            rename()
        raise error

    return hook


def test_disk_full_at_any_rename_leaves_things_as_they_were(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    total = _count_renames(monkeypatch, tmp_path / "count")
    capsys.readouterr()

    for number in range(1, total + 1):
        directory = tmp_path / f"try{number}"
        fake = _rebuild(monkeypatch, directory)
        before = _files(directory)
        with monkeypatch.context() as patch:
            _observe(patch, RENAMES, _fail_at(number, OSError(errno.ENOSPC, "No space left on device")))
            _assert_fails(capsys, caplog, fake.run, 1, "write")
        assert _files(directory) == before, f"rename {number} of {total}"


@pytest.mark.parametrize("after", [False, True], ids=["before the rename", "just after the rename"])
def test_interrupting_a_rebuild_keeps_a_prepared_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, after: bool
) -> None:
    total = _count_renames(monkeypatch, tmp_path / "count")

    for number in range(1, total + 1):
        fake = _rebuild(monkeypatch, tmp_path / f"try{number}")
        with monkeypatch.context() as patch:
            _observe(patch, RENAMES, _fail_at(number, KeyboardInterrupt(), after))
            # Stopping with an exit code or with the interrupt are both acceptable.
            with contextlib.suppress(KeyboardInterrupt):
                fake.run()

        assert _prepared().is_file(), f"no prepared file after rename {number} of {total}"
        for name, content in _files(_prepared().parent).items():
            assert b"hbk-" not in content and b"bad-" not in content, f"{name} after rename {number}"


def test_prepared_file_is_never_missing_during_a_rebuild(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    # A killed process or a power cut runs no clean-up, so the file must be there after every single step.
    fake = _rebuild(monkeypatch, tmp_path / "rebuild")
    missing: list[bool] = []

    def watch(step: Callable[[], None]) -> None:
        step()
        missing.append(not _prepared().is_file())

    with monkeypatch.context() as patch:
        _observe(patch, (*RENAMES, "unlink", "remove"), watch)
        assert fake.run() == 0

    assert missing
    assert not any(missing)


def _assert_folder_not_shown(*texts: str) -> None:
    _assert_quiet(*texts)
    for text in texts:
        assert HELD not in text


@pytest.mark.parametrize("fault", ["cannot be read", "reads back empty"])
def test_failed_read_back_does_not_show_the_folder(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    fault: str,
) -> None:
    _put_older_files()
    fake = _fake(tmp_path, _source_rows())
    before = _files(tmp_path)
    real_open = io.open
    faults: list[object] = []

    def faulty(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:  # noqa: ANN401
        written = not isinstance(file, int) and Path(file).is_relative_to(tmp_path / HELD)
        if not written or Path(file).name == "download.partial" or set("wax+") & set(mode):
            return real_open(file, mode, *args, **kwargs)
        faults.append(file)
        if fault == "cannot be read":
            raise OSError(errno.EIO, "Input/output error", str(file))
        return io.BytesIO() if "b" in mode else io.StringIO()

    caplog.set_level(logging.DEBUG)
    with monkeypatch.context() as patch:
        patch.setattr(io, "open", faulty)
        patch.setattr(builtins, "open", faulty)
        code = fake.run()

    captured = capsys.readouterr()
    assert faults, "nothing in the held-back folder was read back"
    assert (code, captured.out) == (1, "")
    assert "Error" in captured.err
    _assert_folder_not_shown(captured.err, caplog.text)
    assert _files(tmp_path) == before


@pytest.mark.parametrize(
    ("options", "codes"),
    [({}, (0, 1)), ({"sha256": "0" * 64}, (1,)), ({"fails": True}, (1,))],
    ids=["after success", "after a wrong fingerprint", "after a failed download"],
)
def test_failed_clean_up_does_not_show_the_folder(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    options: dict[str, Any],
    codes: tuple[int, ...],
) -> None:
    fake = _fake(tmp_path, _source_rows(), **options)
    refused: list[object] = []

    def refusing(real: Callable[..., None]) -> Callable[..., None]:
        def delete(path: Any, *args: Any, **kwargs: Any) -> None:  # noqa: ANN401
            if Path(path).is_relative_to(tmp_path / HELD) and os.path.lexists(path):
                refused.append(path)
                raise PermissionError(errno.EACCES, "Permission denied", str(path))
            real(path, *args, **kwargs)

        return delete

    caplog.set_level(logging.DEBUG)
    with monkeypatch.context() as patch:
        patch.setattr(os, "unlink", refusing(os.unlink))
        patch.setattr(os, "remove", refusing(os.remove))
        code = fake.run()

    assert refused, "nothing in the held-back folder was cleaned up"
    assert code in codes
    _assert_folder_not_shown(capsys.readouterr().err, caplog.text)


# --- Check 11 and the benchmark ---


def test_git_ignores_the_data_folder() -> None:
    assert "/data/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


def test_benchmark_refuses_to_run_without_prepared_data() -> None:
    script = ROOT / "benchmarks" / "response_time.py"
    results = ROOT / "benchmarks" / "results.jsonl"
    assert script.is_file()
    before = results.read_bytes() if results.exists() else None

    done = subprocess.run([sys.executable, str(script)], cwd=ROOT, capture_output=True, text=True, timeout=120)

    assert done.returncode != 0
    assert "prepare" in (done.stdout + done.stderr).lower()
    assert "Traceback" not in done.stderr
    assert (results.read_bytes() if results.exists() else None) == before


@pytest.mark.parametrize("matches", [True, False], ids=["pinned source", "another source"])
def test_benchmark_accepts_only_data_from_the_pinned_source(tmp_path: Path, matches: bool) -> None:
    _put_prepared(GOOD)
    if matches:
        meta = {"records": len(GOOD), "source_sha256": _config().SOURCE.sha256}
        _companion().write_text(json.dumps(meta), encoding="utf-8")
    real_results = ROOT / "benchmarks" / "results.jsonl"
    before = real_results.read_bytes() if real_results.exists() else None
    # A copy of the script in a made-up project, so that no run here can reach the real results log.
    project = tmp_path / "project"
    shutil.copytree(ROOT / "benchmarks", project / "benchmarks", ignore=shutil.ignore_patterns("results.jsonl"))
    launch = (
        "import runpy, sys; from pathlib import Path; import fix_or_bin.config as config; "
        "config.PROJECT_ROOT = Path(sys.argv[1]); sys.argv = sys.argv[2:]; "
        "runpy.run_path(sys.argv[0], run_name='__main__')"
    )
    script = project / "benchmarks" / "response_time.py"

    done = subprocess.run(
        [sys.executable, "-c", launch, str(project), str(script), "--runs", "1"],
        env={**os.environ, "GIT_DIR": str(ROOT / ".git"), "GIT_WORK_TREE": str(ROOT)},
        capture_output=True,
        text=True,
        timeout=120,
    )

    assert (real_results.read_bytes() if real_results.exists() else None) == before
    assert "Traceback" not in done.stderr
    assert (done.returncode == 0) is matches, done.stderr
    assert (project / "benchmarks" / "results.jsonl").exists() is matches
    if not matches:
        assert "prepare" in done.stderr.lower()
