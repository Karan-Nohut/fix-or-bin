"""Download the repair records and prepare them: python -m fix_or_bin.prepare <held-back folder>.

Only the user runs this on the real source, as it contains the held-back test records.
Messages never contain row contents, or anything about held-back records except their number.
"""

import http.client
import json
import os
import sys
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import timedelta
from pathlib import Path
from typing import Protocol

from fix_or_bin.config import HELD_BACK_FROM, ITEMS, PROJECT_ROOT, SOURCE, Source, companion_path, prepared_path
from fix_or_bin.split import PrepareError, SplitReport, count_rows, split_source

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2

_HELD_BACK_NAME = "held_back.csv"
_DOWNLOAD_NAME = "download.partial"
_TIMEOUT_SECONDS = 60
_CHUNK_BYTES = 1024 * 1024


class _Response(Protocol):
    def read(self, size: int, /) -> bytes: ...

    def geturl(self) -> str: ...


_Opener = Callable[..., AbstractContextManager[_Response]]


class _Refused(Exception):
    """Refused before anything is downloaded."""


def download(url: str, destination: Path, *, max_bytes: int = SOURCE.size, opener: _Opener | None = None) -> None:
    """Save url to destination over https. Every failure is an OSError."""
    _require_https(url)
    open_url = urllib.request.urlopen if opener is None else opener
    try:
        with open_url(url, timeout=_TIMEOUT_SECONDS) as response:
            _require_https(response.geturl())  # a redirect must not leave https
            _save(response, destination, max_bytes)
    except http.client.HTTPException as error:
        raise OSError("the server's response was cut off or invalid") from error


def _require_https(url: str) -> None:
    if not url.lower().startswith("https://"):
        raise OSError("only https addresses are allowed")


def _save(response: _Response, destination: Path, max_bytes: int) -> None:
    received = 0
    with destination.open("wb") as handle:
        # Stopping just past the limit leaves a file that fails the size check.
        while received <= max_bytes and (chunk := response.read(_CHUNK_BYTES)):
            handle.write(chunk)
            received += len(chunk)


def is_inside_project(folder: Path) -> bool:
    resolved = folder.resolve()
    project = PROJECT_ROOT.resolve()
    # Whole parts, so that a sibling with a similar name is not mistaken for the project.
    parts = [os.path.normcase(part) for part in resolved.parts]
    project_parts = [os.path.normcase(part) for part in project.parts]
    if parts[: len(project_parts)] == project_parts:
        return True
    # The same folder can be reached by another spelling, such as a network or substituted drive.
    return any(path.exists() and os.path.samefile(path, project) for path in (resolved, *resolved.parents))


def main(argv: list[str] | None = None, source: Source = SOURCE, fetch: Callable[[str, Path], None] = download) -> int:
    words = sys.argv[1:] if argv is None else argv
    try:
        folder = _choose_folder(words)
        report = _prepare(folder, source, fetch)
    except _Refused as refusal:
        _print_error(str(refusal))
        return EXIT_REFUSED
    except PrepareError as error:
        _print_error(f"Error: {error}")
        return EXIT_FAILED
    except OSError as error:
        _print_error(
            f"Error: could not write or read the prepared files ({_reason(error)}). "
            "Check free space and permissions, then run the command again."
        )
        return EXIT_FAILED
    print("\n".join(_summary(report)))
    return EXIT_OK


def _choose_folder(words: list[str]) -> Path:
    if len(words) != 1 or not words[0].strip():
        raise _Refused("Give exactly one held-back folder: python -m fix_or_bin.prepare <folder outside the project>")
    folder = Path(words[0])
    try:
        inside = is_inside_project(folder)
        exists = (folder / _HELD_BACK_NAME).exists()
    except (OSError, RuntimeError) as error:
        raise _Refused("The held-back folder cannot be checked. Choose another folder outside the project.") from error
    if inside:
        raise _Refused("The held-back folder must be outside the project. Choose another folder.")
    if exists:
        raise _Refused(f"{_HELD_BACK_NAME} already exists in that folder. It is never overwritten; choose another.")
    return folder


def _prepare(folder: Path, source: Source, fetch: Callable[[str, Path], None]) -> SplitReport:
    prepared = prepared_path()
    prepared.parent.mkdir(parents=True, exist_ok=True)
    partial = prepared.parent / _DOWNLOAD_NAME
    partial.unlink(missing_ok=True)  # left by a run that was killed
    try:
        try:
            fetch(source.url, partial)
        except OSError as error:
            raise PrepareError(
                f"The download failed: could not fetch the file or save it to disk ({_reason(error)}). "
                "Check your connection and free space, then run the command again."
            ) from error
        return _split_and_publish(partial, source, prepared, folder)
    finally:
        _delete_download(partial)


def _delete_download(partial: Path) -> None:
    try:
        partial.unlink(missing_ok=True)
    except OSError as error:
        _print_error(
            f"Warning: could not delete {_DOWNLOAD_NAME} in the data folder ({_reason(error)}). "
            "It contains held-back records, so delete it by hand."
        )


def _split_and_publish(partial: Path, source: Source, prepared: Path, folder: Path) -> SplitReport:
    """Everything is written under temporary names, so a failure leaves no new or partial file."""
    folder.mkdir(parents=True, exist_ok=True)
    finals = (folder / _HELD_BACK_NAME, prepared, companion_path(prepared))
    temporaries = [final.with_name(final.name + ".partial") for final in finals]
    held_back, older, companion = temporaries
    try:
        report = split_source(partial, source, older, held_back)
        meta = {"records": report.kept, "source_sha256": source.sha256}
        companion.write_text(json.dumps(meta), encoding="utf-8")
        if (count_rows(older), count_rows(held_back)) != (report.kept, report.held_back):
            raise PrepareError("The files written did not read back with the right counts. Run the command again.")
        publish(list(zip(temporaries, finals, strict=True)))
        return report
    finally:
        for temporary in temporaries:
            temporary.unlink(missing_ok=True)


def publish(moves: list[tuple[Path, Path]]) -> None:
    """Rename every file into place, or put back exactly what was there before."""
    started: list[tuple[Path, Path | None]] = []
    try:
        for temporary, final in moves:
            if final.is_dir():
                raise IsADirectoryError(f"{final.name} is a folder")
            backup = None
            if final.exists():
                backup = final.with_name(final.name + ".previous")
                os.replace(final, backup)
            started.append((final, backup))
            os.replace(temporary, final)
    except BaseException:
        _roll_back(started)
        raise
    for _, backup in started:
        if backup is not None:
            _delete_backup(backup)


def _delete_backup(backup: Path) -> None:
    # The new files are all in place by now, so this must not turn success into failure.
    try:
        backup.unlink()
    except OSError as error:
        _print_error(f"Warning: could not delete the old copy {backup.name} ({_reason(error)}).")


def _roll_back(started: list[tuple[Path, Path | None]]) -> None:
    for final, backup in reversed(started):
        try:
            if backup is None:
                final.unlink(missing_ok=True)
            else:
                os.replace(backup, final)
        except OSError as error:
            kept = "" if backup is None else f" The older file is saved as {backup.name}."
            _print_error(f"Warning: could not undo the change to {final.name} ({_reason(error)}).{kept}")


def _reason(error: OSError) -> str:
    # str(error) would show full paths, including the held-back folder.
    reason = getattr(error, "reason", None) or error.strerror
    return str(reason) if reason else type(error).__name__


def _print_error(message: str) -> None:
    print(message.encode("ascii", "backslashreplace").decode("ascii"), file=sys.stderr)


def _summary(report: SplitReport) -> list[str]:
    split = f"{HELD_BACK_FROM.day} {HELD_BACK_FROM:%B %Y}"
    last = HELD_BACK_FROM - timedelta(days=1)
    lines = [
        "Prepared data saved.",
        f"Kept (up to {last.day} {last:%B %Y}): {report.kept} records",
        f"Held back (from {split}): {report.held_back} records",
        f"Rejected: {sum(report.rejected.values())} rows",
    ]
    lines += [f"  {reason}: {count}" for reason, count in report.rejected.most_common()]
    lines += [f"Kept UK records for {item.name}: {report.kept_uk[item.category]}" for item in ITEMS]
    return lines


if __name__ == "__main__":
    sys.exit(main())
