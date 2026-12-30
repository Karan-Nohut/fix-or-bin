"""Acceptance tests for slice 1.2 (docs/plans/slice-1.2.md). Only the public interface is used.

Every record here is made up. Nothing may use the network.
"""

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


def _older_uk(skip: str = "") -> Rows:
    rows: Rows = []
    for item, count in UK_OLDER.items():
        if item == skip:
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


def _source_rows(skip: str = "") -> Rows:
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
        self.calls.append((url, destination))
        destination.write_bytes(self.data[: len(self.data) // 2] if self.fails else self.data)
        if self.fails:
            raise OSError("connection lost")

    def run(self, *argv: str) -> int:
        folder = argv or (str(self.directory / "held"),)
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
    expected: str,
) -> None:
    caplog.set_level(logging.DEBUG)

    assert run() == code

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.strip()
    assert captured.err.isascii()
    assert expected.lower() in captured.err.lower()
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
    partial = _prepared().parent / "download.partial"
    if leftover:
        partial.parent.mkdir(parents=True)
        partial.write_text("left by a killed run", encoding="utf-8")
    caplog.set_level(logging.DEBUG)

    assert fake.run() == 0

    captured = capsys.readouterr()
    assert fake.calls == [(fake.source.url, partial)]
    assert set(_files(_prepared().parent)) == {Path(_prepared().name), Path(_companion().name)}
    assert set(_files(tmp_path / "held")) == {Path("held_back.csv")}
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

    kept = {row["id"] for row in _read(_prepared())[1]}
    held = {row["id"] for row in _read(tmp_path / "held" / "held_back.csv")[1]}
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
        (tmp_path / "held" / "held_back.csv", [row for row in rows if row["event_date"] >= "2025-08-01"]),
    ):
        header, written = _read(path)
        assert header == list(ALL_COLUMNS)
        assert sorted(written, key=lambda row: row["id"]) == sorted(expected, key=lambda row: row["id"])
    meta = json.loads(_companion().read_text(encoding="utf-8"))
    assert meta == {"records": len(_older_uk()) + len(AWKWARD), "source_sha256": fake.source.sha256}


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


def test_existing_held_back_data_is_not_overwritten(
    capsys: pytest.CaptureFixture[str], caplog: pytest.LogCaptureFixture, tmp_path: Path
) -> None:
    _put_older_files()
    (tmp_path / "held").mkdir()
    (tmp_path / "held" / "held_back.csv").write_text(f"hbk-1,{SECRET}\n", encoding="utf-8")
    before = _files(tmp_path)

    _assert_fails(capsys, caplog, _refused(str(tmp_path / "held")), 2, "already exists")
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


FAILURES: dict[str, tuple[Callable[[Path], _Fake], str]] = {
    "download fails": (lambda d: _fake(d, _source_rows(), fails=True), "download"),
    "wrong size": (lambda d: _fake(d, _source_rows(), size_error=1), "fingerprint"),
    "wrong fingerprint": (lambda d: _fake(d, _source_rows(), sha256="0" * 64), "fingerprint"),
    "one record missing": (lambda d: _fake(d, _source_rows(), extra=1), "count"),
    "one record extra": (lambda d: _fake(d, _source_rows(), extra=-1), "count"),
    "id that is not counted": (lambda d: _fake(d, [*_source_rows(), _record("noid")]), "count"),
    "row without id": (lambda d: _fake(d, [*_source_rows(), _record("")], extra=-1), "add up"),
    "row the count misses": (lambda d: _fake(d, [*_source_rows(), _record("noid")], extra=-1), "add up"),
    "merged, held-back row": (_embedded("abc-999,"), "merged"),
    "merged, older row": (_embedded("abc-999,", field="brand", row=0), "merged"),
    "merged, quoted id": (_embedded('"abc-999",'), "merged"),
    "merged, windows line break": (_embedded("abc-999,", newline="\r\n"), "merged"),
    "merged by stray quotes": (_stray_quote, "merged"),
    "over 1% rejected": (lambda d: _fake(d, [*_source_rows(), *_bad_rows(2, 2)]), "rejected"),
    **{f"no UK {item} records": ((lambda d, item=item: _fake(d, _source_rows(skip=item))), item) for item in ITEMS},
    "unreadable CSV": (_tail(f'abc-998,"{SECRET}'.encode()), ""),
    "not UTF-8": (_tail(f"abc-998,{SECRET} caf\u00e9\r\n".encode("latin-1")), ""),
    "fingerprint before count": (lambda d: _fake(d, _source_rows(), extra=1, sha256="0" * 64), "fingerprint"),
    "count before rejected": (lambda d: _fake(d, [*_source_rows(), *_bad_rows(4)], extra=1), "count"),
    "rejected before missing item": (
        lambda d: _fake(d, [*_source_rows(skip="lamp"), *_bad_rows(4)]),
        "rejected",
    ),
}


@pytest.mark.parametrize(("build", "expected"), FAILURES.values(), ids=FAILURES.keys())
def test_failure_writes_nothing_and_keeps_the_older_file(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    tmp_path: Path,
    build: Callable[[Path], _Fake],
    expected: str,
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
    partial = _prepared().parent / "download.partial"
    partial.write_text("left by a killed run", encoding="utf-8")

    assert _fake(tmp_path, _source_rows(), fails=True).run() == 1
    assert not partial.exists()


def _block_held_back_folder(directory: Path) -> str:
    (directory / "a-file").write_text("not a folder", encoding="utf-8")
    return str(directory / "a-file" / "held")


def _block_prepared_file(directory: Path) -> str:
    _prepared().unlink()
    _prepared().mkdir()
    return str(directory / "held")


def _block_companion(directory: Path) -> str:
    _companion().unlink()
    _companion().mkdir()
    return str(directory / "held")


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


@pytest.mark.parametrize("failing_rename", [1, 2, 3])
def test_disk_full_while_renaming_leaves_no_new_file(
    capsys: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    failing_rename: int,
) -> None:
    _put_older_files()
    fake = _fake(tmp_path, _source_rows())
    before = _files(tmp_path)
    renames: list[object] = []

    def disk_full_once(real: Callable[..., None]) -> Callable[..., None]:
        def rename(*args: Any, **kwargs: Any) -> None:  # noqa: ANN401
            renames.append(args)
            if len(renames) == failing_rename:
                raise OSError(errno.ENOSPC, "No space left on device")
            real(*args, **kwargs)

        return rename

    # Every output is renamed into place, and pathlib and shutil renames go through these two.
    monkeypatch.setattr(os, "replace", disk_full_once(os.replace))
    monkeypatch.setattr(os, "rename", disk_full_once(os.rename))

    _assert_fails(capsys, caplog, fake.run, 1, "write")
    assert _files(tmp_path) == before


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
