"""Time the whole command for each item: python benchmarks/response_time.py [--runs N]."""

import argparse
import json
import math
import random
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

from fix_or_bin.config import (
    BENCHMARK_RUNS,
    BENCHMARK_SEED,
    ITEMS,
    PROJECT_ROOT,
    companion_path,
    prepared_path,
)

RESULTS = PROJECT_ROOT / "benchmarks" / "results.jsonl"
METRIC = "response time of the whole command, seconds, real repair records"


class BenchmarkError(Exception):
    """The benchmark cannot give a trustworthy number."""


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=BENCHMARK_RUNS, help="runs for each item")
    runs: int = parser.parse_args(argv).runs
    if runs < 1:
        parser.error("--runs must be at least 1")
    try:
        entry = _measure(runs)
        with RESULTS.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(entry) + "\n")
    except (BenchmarkError, OSError, subprocess.SubprocessError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(json.dumps(entry, indent=2))
    return 0


def percentile(values: list[float], percent: int) -> float:
    """Nearest rank: the smallest value with at least this percentage of values at or below it."""
    if not values:
        raise ValueError("no values")
    return sorted(values)[math.ceil(percent * len(values) / 100) - 1]


def run_order(runs: int, seed: int) -> list[str]:
    """Shuffled, so that a slow spell on the PC does not fall on one item."""
    order = [item.name for item in ITEMS for _ in range(runs)]
    random.Random(seed).shuffle(order)
    return order


def first_result(path: Path) -> object:
    """The first logged result for this metric is the baseline, or None if this is the first."""
    if not path.exists():
        return None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError as error:
            raise BenchmarkError(f"{path.name} has a line that is not JSON; nothing was added") from error
        if isinstance(entry, dict) and entry.get("metric") == METRIC:
            return entry.get("result")
    return None


def _measure(runs: int) -> dict[str, object]:
    data_version = _data_version()
    # Checked before timing, so that a problem does not waste the runs.
    baseline = first_result(RESULTS)
    commit = _commit()
    order = run_order(runs, BENCHMARK_SEED)
    times = [_time_once(item) for item in order]
    return {
        "date": date.today().isoformat(),
        "commit": commit,
        "data_version": data_version,
        "seed": BENCHMARK_SEED,
        "sample_size": len(times),
        "metric": METRIC,
        "baseline": baseline,
        "result": {"p95_seconds": round(percentile(times, 95), 3), "median_seconds": round(percentile(times, 50), 3)},
    }


def _data_version() -> str:
    prepared = prepared_path()
    if not prepared.exists():
        raise BenchmarkError("there is no prepared data. Run python -m fix_or_bin.prepare first.")
    try:
        meta = json.loads(companion_path(prepared).read_text(encoding="utf-8"))
        return f"{meta['source_sha256']}, {meta['records']} records"
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise BenchmarkError("the prepared data is damaged. Run python -m fix_or_bin.prepare again.") from error


def _commit() -> str:
    commit = _git("rev-parse", "HEAD")
    # The results file changes with every run, so it does not make the code differ from the commit.
    changes = _git("status", "--porcelain", "--", ".", ":(exclude)benchmarks/results.jsonl")
    return f"{commit} with uncommitted changes" if changes else commit


def _git(*arguments: str) -> str:
    done = subprocess.run(["git", *arguments], cwd=PROJECT_ROOT, capture_output=True, text=True, check=True, timeout=60)
    return done.stdout.strip()


def _time_once(item: str) -> float:
    started = time.perf_counter()
    done = subprocess.run([sys.executable, "-m", "fix_or_bin", item], capture_output=True, text=True, timeout=120)
    elapsed = time.perf_counter() - started
    # A failure or the sample data would give a quick, meaningless time.
    if done.returncode != 0 or "UK repair records" not in done.stdout:
        raise BenchmarkError(
            f"the command for {item} did not give real odds. Run python -m fix_or_bin {item} to see why."
        )
    return elapsed


if __name__ == "__main__":
    sys.exit(main())
