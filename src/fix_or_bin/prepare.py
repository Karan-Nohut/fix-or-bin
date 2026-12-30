"""Download the repair records and prepare them: python -m fix_or_bin.prepare <held-back folder>.

Only the user runs this on the real source, as it contains the held-back test records.
Messages never contain row contents, or anything about held-back records except their number.
"""

import http.client
import os
import sys
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import astuple
from datetime import timedelta
from pathlib import Path
from typing import Protocol

from fix_or_bin.config import HELD_BACK_FROM, ITEMS, PROJECT_ROOT, SOURCE, Source, companion_path, prepared_path
from fix_or_bin.console import print_error, reason
from fix_or_bin.publish import discard, publish
from fix_or_bin.split import Outputs, PrepareError, SplitReport, split_source

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_REFUSED = 2

_HELD_BACK_NAME = "held_back.csv"
_REJECTED_NAME = "rejected.csv"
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
    # "x" refuses to write through anything already there, such as a link planted at this name.
    with destination.open("xb") as handle:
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


def _is_inside_repository(folder: Path) -> bool:
    """Coding agents work in repositories. A worktree has a .git file instead of a folder."""
    resolved = folder.resolve()
    return any(os.path.lexists(path / ".git") for path in (resolved, *resolved.parents))


def main(argv: list[str] | None = None, source: Source = SOURCE, fetch: Callable[[str, Path], None] = download) -> int:
    words = sys.argv[1:] if argv is None else argv
    try:
        folder = _choose_folder(words)
        report = _prepare(folder, source, fetch)
    except _Refused as refusal:
        print_error(str(refusal))
        return EXIT_REFUSED
    except PrepareError as error:
        print_error(f"Error: {error}")
        return EXIT_FAILED
    except OSError as error:
        print_error(
            f"Error: could not write or read the prepared files ({reason(error)}). "
            "Check free space and permissions, then run the command again."
        )
        return EXIT_FAILED
    except KeyboardInterrupt:
        print_error("Interrupted. Run the command again with a new, empty folder.")
        return EXIT_FAILED
    print("\n".join(_summary(report)))
    return EXIT_OK


def _choose_folder(words: list[str]) -> Path:
    if len(words) != 1 or not words[0].strip():
        raise _Refused("Give exactly one held-back folder: python -m fix_or_bin.prepare <folder outside the project>")
    folder = Path(words[0])
    try:
        inside = is_inside_project(folder) or _is_inside_repository(folder)
        outputs = (folder / _HELD_BACK_NAME, companion_path(folder / _HELD_BACK_NAME), folder / _REJECTED_NAME)
        existing = [path.name for path in outputs if os.path.lexists(path)]
    except (OSError, RuntimeError) as error:
        raise _Refused("The held-back folder cannot be checked. Choose another folder outside the project.") from error
    if inside:
        raise _Refused("The held-back folder must be outside the project and outside any git repository.")
    if existing:
        raise _Refused(
            f"{existing[0]} already exists in that folder, perhaps left from an unfinished run. "
            "It is never overwritten; use a new, empty subfolder."
        )
    return folder


def _prepare(folder: Path, source: Source, fetch: Callable[[str, Path], None]) -> SplitReport:
    """Everything from the source stays in the held-back folder, except the older records at the end."""
    prepared = prepared_path()
    prepared.parent.mkdir(parents=True, exist_ok=True)
    folder.mkdir(parents=True, exist_ok=True)
    partial = folder / _DOWNLOAD_NAME
    partial.unlink(missing_ok=True)  # left by a run that was killed
    held_back = folder / _HELD_BACK_NAME
    finals = Outputs(held_back, companion_path(held_back), folder / _REJECTED_NAME, prepared, companion_path(prepared))
    temporaries = Outputs(*(path.with_name(path.name + ".partial") for path in astuple(finals)))
    try:
        _download_source(source, partial, fetch)
        report = split_source(partial, source, temporaries)
        publish(list(zip(astuple(temporaries), astuple(finals), strict=True)))
        return report
    finally:
        # Each on its own, so that one failure does not leave the others behind.
        for temporary in astuple(temporaries):
            discard(temporary)
        discard(partial, " It is in the held-back folder and contains held-back records, so delete it by hand.")


def _download_source(source: Source, partial: Path, fetch: Callable[[str, Path], None]) -> None:
    print_error(f"Download started: {source.size / 1_000_000:.1f} MB. This can take a few minutes.")
    try:
        fetch(source.url, partial)
    except OSError as error:
        raise PrepareError(
            f"The download failed: could not fetch the file or save it to disk ({reason(error)}). "
            "Check your connection and free space, then run the command again."
        ) from error


def _summary(report: SplitReport) -> list[str]:
    split = f"{HELD_BACK_FROM.day} {HELD_BACK_FROM:%B %Y}"
    last = HELD_BACK_FROM - timedelta(days=1)
    lines = [
        "Prepared data saved.",
        f"Kept (up to {last.day} {last:%B %Y}): {report.kept} records",
        f"Held back (from {split}): {report.held_back} records",
        f"Rejected: {sum(report.rejected.values())} rows, saved in {_REJECTED_NAME}",
    ]
    lines += [f"  {why}: {count}" for why, count in report.rejected.most_common()]
    lines += [f"Kept UK records for {item.name}: {report.kept_uk[item.category]}" for item in ITEMS]
    return lines


if __name__ == "__main__":
    sys.exit(main())
