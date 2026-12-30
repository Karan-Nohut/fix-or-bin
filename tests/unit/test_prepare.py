import http.client
import io
import os
import urllib.error
from collections.abc import Callable
from email.message import Message
from pathlib import Path

import pytest

from fix_or_bin.config import PROJECT_ROOT
from fix_or_bin.console import print_error
from fix_or_bin.prepare import download, is_inside_project, main
from fix_or_bin.publish import publish
from fix_or_bin.split import count_record_starts


class _Response(io.BytesIO):
    def __init__(self, data: bytes, url: str = "https://example.invalid/a.csv") -> None:
        super().__init__(data)
        self.url = url

    def geturl(self) -> str:
        return self.url


def test_download_saves_the_file_over_https_with_a_timeout(tmp_path: Path) -> None:
    calls: list[tuple[str, float]] = []

    def opener(url: str, timeout: float) -> _Response:
        calls.append((url, timeout))
        return _Response(b"abc" * 1000)

    download("https://example.invalid/a.csv", tmp_path / "out", max_bytes=3000, opener=opener)

    assert (tmp_path / "out").read_bytes() == b"abc" * 1000
    assert calls[0][0] == "https://example.invalid/a.csv"
    assert calls[0][1] > 0


def test_download_stops_once_more_than_the_expected_size_has_arrived(tmp_path: Path) -> None:
    response = _Response(b"x" * 5_000_000)

    download("https://example.invalid/a.csv", tmp_path / "out", max_bytes=10, opener=lambda url, timeout: response)

    assert 10 < (tmp_path / "out").stat().st_size < 5_000_000


def test_download_refuses_an_address_that_is_not_https(tmp_path: Path) -> None:
    def opener(url: str, timeout: float) -> _Response:
        pytest.fail("must not be opened")

    with pytest.raises(OSError, match="https"):
        download("http://example.invalid/a.csv", tmp_path / "out", max_bytes=10, opener=opener)


def test_download_refuses_a_redirect_away_from_https(tmp_path: Path) -> None:
    response = _Response(b"abc", url="http://example.invalid/a.csv")

    with pytest.raises(OSError, match="https"):
        download("https://example.invalid/a.csv", tmp_path / "out", max_bytes=10, opener=lambda url, timeout: response)

    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize(
    "error",
    [
        urllib.error.URLError("no route"),
        urllib.error.HTTPError("https://example.invalid", 404, "Not Found", Message(), None),
        TimeoutError("timed out"),
        http.client.IncompleteRead(b""),
    ],
    ids=["url", "http status", "timeout", "cut off"],
)
def test_download_failures_are_os_errors(tmp_path: Path, error: Exception) -> None:
    def opener(url: str, timeout: float) -> _Response:
        raise error

    with pytest.raises(OSError):
        download("https://example.invalid/a.csv", tmp_path / "out", max_bytes=10, opener=opener)


@pytest.mark.parametrize("name", [f"{PROJECT_ROOT.name}-held", f"{PROJECT_ROOT.name}2", PROJECT_ROOT.name[:-1]])
def test_a_folder_beside_the_project_with_a_similar_name_is_outside(name: str) -> None:
    assert not is_inside_project(PROJECT_ROOT.parent / name)


def test_the_project_and_its_folders_are_inside() -> None:
    assert is_inside_project(PROJECT_ROOT)
    assert is_inside_project(PROJECT_ROOT / "data" / "not-yet-made")
    assert not is_inside_project(PROJECT_ROOT.parent)


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (b"", 0),
        (b"id,problem\n", 0),
        (b'id,x\nabc-1,a\r\n"abcd-22",b\n', 2),
        (b"abc-1,no newline at the end", 1),
        (b'abc--1,x\n_abc1,x\nabc1,x\nabc-,x\n-1,x\nabc-1 ,x\n abc-1,x\n"abc-1,x\n""abc-1"",x\nabc-1\n', 0),
        (b"abc-1,\xff\xfe\n", 1),
    ],
    ids=["empty", "header only", "quoted or not", "no final newline", "not record starts", "not UTF-8"],
)
def test_count_of_record_starts(tmp_path: Path, content: bytes, expected: int) -> None:
    path = tmp_path / "file.csv"
    path.write_bytes(content)

    assert count_record_starts(path) == expected


def _refuse(monkeypatch: pytest.MonkeyPatch, owner: object, name: str, fails: Callable[[Path], bool]) -> None:
    real = getattr(owner, name)

    def refusing(first: Path, *args: object, **kwargs: object) -> object:
        if fails(Path(first)):
            raise PermissionError(13, "Permission denied", str(first))
        return real(first, *args, **kwargs)

    monkeypatch.setattr(owner, name, refusing)


def test_a_download_that_cannot_be_deleted_is_reported_without_paths(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def fetch(url: str, destination: Path) -> None:
        destination.write_bytes(b"not the expected file")
        _refuse(monkeypatch, Path, "unlink", lambda path: path == destination)

    assert main([str(tmp_path / "held")], fetch=fetch) == 1

    error = capsys.readouterr().err
    assert "delete it by hand" in error
    assert str(tmp_path) not in error


def test_a_change_that_cannot_be_undone_says_where_the_older_file_is(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    first, second = tmp_path / "first.csv", tmp_path / "second.csv"
    first.write_text("older", encoding="utf-8")
    (tmp_path / "new").write_text("newer", encoding="utf-8")
    # The second new file is missing, so publishing fails; restoring the first is then refused too.
    _refuse(monkeypatch, os, "replace", lambda path: path.name.endswith(".previous"))

    with pytest.raises(OSError):
        publish([(tmp_path / "new", first), (tmp_path / "absent", second)])

    assert "first.csv.previous" in capsys.readouterr().err
    assert (tmp_path / "first.csv.previous").read_text(encoding="utf-8") == "older"


def test_an_old_copy_that_cannot_be_deleted_does_not_undo_success(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    final, new = tmp_path / "file.csv", tmp_path / "new"
    final.write_text("older", encoding="utf-8")
    new.write_text("newer", encoding="utf-8")
    _refuse(monkeypatch, Path, "unlink", lambda path: path.name.endswith(".previous"))

    publish([(new, final)])

    assert final.read_text(encoding="utf-8") == "newer"
    assert "file.csv.previous" in capsys.readouterr().err


def test_download_does_not_write_over_an_existing_file(tmp_path: Path) -> None:
    (tmp_path / "out").write_bytes(b"older")

    with pytest.raises(FileExistsError):
        download(
            "https://example.invalid/a.csv",
            tmp_path / "out",
            max_bytes=10,
            opener=lambda url, timeout: _Response(b"new"),
        )

    assert (tmp_path / "out").read_bytes() == b"older"


def test_a_failed_download_says_so(capsys: pytest.CaptureFixture[str], tmp_path: Path) -> None:
    def fetch(url: str, destination: Path) -> None:
        raise OSError("connection lost")

    assert main([str(tmp_path / "held")], fetch=fetch) == 1

    assert "download failed" in capsys.readouterr().err


def test_error_messages_cannot_control_the_terminal(capsys: pytest.CaptureFixture[str]) -> None:
    print_error("a\x1b[2J\r\n\x07b\x7f caf\u00e9")

    assert capsys.readouterr().err == "a\\x1b[2J\\r\\n\\x07b\\x7f caf\\xe9\n"
