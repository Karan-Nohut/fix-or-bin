"""Parts shared by the benchmark scripts."""

import json
import subprocess
from pathlib import Path

from fix_or_bin.config import HELD_BACK_FROM, SOURCE, companion_path, prepared_path


class BenchmarkError(Exception):
    """The benchmark cannot give a trustworthy number."""


def data_version() -> str:
    """Names the prepared data, and refuses any that is missing or not from the pinned source."""
    prepared = prepared_path()
    if not prepared.exists():
        raise BenchmarkError("there is no prepared data. Run python -m fix_or_bin.prepare first.")
    try:
        meta = json.loads(companion_path(prepared).read_text(encoding="utf-8"))
        source_sha256, records = meta["source_sha256"], meta["records"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise BenchmarkError("the prepared data is damaged. Run python -m fix_or_bin.prepare again.") from error
    if source_sha256 != SOURCE.sha256:
        raise BenchmarkError("the prepared data is not from the pinned source. Run python -m fix_or_bin.prepare.")
    return f"{source_sha256}, {records} records, held back from {HELD_BACK_FROM.isoformat()}"


def current_commit(root: Path) -> str:
    commit = _git(root, "rev-parse", "HEAD")
    # The results file changes with every run, so it does not make the code differ from the commit.
    changes = _git(root, "status", "--porcelain", "--", ".", ":(exclude)benchmarks/results.jsonl")
    return f"{commit} with uncommitted changes" if changes else commit


def append_entry(path: Path, entry: dict[str, object]) -> None:
    """Older entries are never touched."""
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(entry) + "\n")


def _git(root: Path, *arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True, check=True, timeout=60)
    return done.stdout.strip()
