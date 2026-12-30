import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from fix_or_bin.config import PROJECT_ROOT, SOURCE, companion_path
from fix_or_bin.loader import REQUIRED_COLUMNS


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("response_time", PROJECT_ROOT / "benchmarks" / "response_time.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("values", "percent", "expected"),
    [
        ([7.0], 95, 7.0),
        (list(range(100, 0, -1)), 95, 95),
        (list(range(1, 21)), 95, 19),
        (list(range(1, 22)), 95, 20),
        ([3.0, 1.0, 2.0], 50, 2.0),
    ],
)
def test_percentile_is_the_nearest_rank(values: list[float], percent: int, expected: float) -> None:
    assert _script().percentile(values, percent) == expected


def test_percentile_of_nothing_is_an_error() -> None:
    with pytest.raises(ValueError):
        _script().percentile([], 95)


def test_every_item_is_timed_equally_in_a_repeatable_order() -> None:
    script = _script()

    order = script.run_order(runs=3, seed=1)

    assert order == script.run_order(runs=3, seed=1)
    assert sorted(order) == sorted(["lamp", "vacuum", "laptop", "toaster", "kettle"] * 3)


def test_baseline_is_the_first_result_for_the_metric(tmp_path: Path) -> None:
    script = _script()
    path = tmp_path / "results.jsonl"
    assert script.first_result(path, "wanted") is None

    lines = ['{"metric": "other", "result": 1}', '{"metric": "wanted", "result": 2}']
    lines.append('{"metric": "wanted", "result": 3}')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    assert script.first_result(path, "wanted") == 2


def test_quick_and_full_runs_are_different_warm_metrics() -> None:
    script = _script()

    names = {script.metric_name(runs) for runs in (4, 20, 7)}

    assert len(names) == 3
    assert all("warm" in name for name in names)
    assert "quick" in script.metric_name(4) and "full" in script.metric_name(20)


def _made_up_prepared_data(directory: Path) -> Path:
    items = ("Lamp", "Vacuum", "Laptop", "Toaster", "Kettle")
    lines = [",".join(REQUIRED_COLUMNS)]
    lines += [f"abc-{n},T,GBR,,{item},,,,,Fixed,,T,2024-03-15,broken" for n, item in enumerate(items)]
    path = directory / "repairs.csv"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    companion_path(path).write_text(json.dumps({"records": 5, "source_sha256": SOURCE.sha256}), encoding="utf-8")
    return path


def test_a_run_appends_one_line_and_keeps_the_older_ones(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    script = _script()
    results = tmp_path / "results.jsonl"
    monkeypatch.setattr(script, "RESULTS", results)
    monkeypatch.setenv("FIX_OR_BIN_DATA", str(_made_up_prepared_data(tmp_path)))

    assert script.main(["--runs", "1"]) == 0
    first_line = results.read_text(encoding="utf-8")
    assert script.main(["--runs", "1"]) == 0

    text = results.read_text(encoding="utf-8")
    assert text.startswith(first_line)
    first, second = (json.loads(line) for line in text.splitlines())
    expected = {"date", "commit", "data_version", "seed", "sample_size", "metric", "baseline", "result", "machine"}
    assert set(first) == expected
    assert set(first["machine"]) == {"system", "cpus"}
    assert "held back from 2025-08-01" in first["data_version"]
    assert first["sample_size"] == 5
    assert first["baseline"] is None
    assert second["baseline"] == first["result"]
    assert 0 < first["result"]["median_seconds"] <= first["result"]["p95_seconds"]
