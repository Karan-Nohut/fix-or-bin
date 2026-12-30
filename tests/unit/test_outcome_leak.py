import importlib.util
import math
import sys
from datetime import date
from types import ModuleType

import pytest

from fix_or_bin.benchmarking import BenchmarkError
from fix_or_bin.config import PROJECT_ROOT
from fix_or_bin.loader import RepairRecord, RepairStatus


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("outcome_leak", PROJECT_ROOT / "benchmarks" / "outcome_leak.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    # dataclass looks its module up here.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_word_model_matches_a_hand_worked_example() -> None:
    script = _script()
    hum, buzz = frozenset({"hum"}), frozenset({"buzz", "rare"})
    examples = [(hum, True)] * 10 + [(frozenset({"buzz"}), True)] * 10 + [(frozenset({"buzz"}), False)] * 9
    examples.append((buzz, False))

    model = script.train(examples)

    # 20 fixed notes and 10 not fixed; smoothing 3; weights halved; "rare" is in only one note.
    assert set(model) == {"hum", "buzz"}
    assert model["hum"] == pytest.approx(0.5 * math.log((13 / 26) / (3 / 16)))
    assert model["buzz"] == pytest.approx(0.5 * math.log((13 / 26) / (13 / 16)))
    odds = math.sqrt(8 / 3)
    assert script.predict(model, frozenset({"hum", "unseen"}), 0.5) == pytest.approx(odds / (1 + odds))
    assert script.predict(model, frozenset(), 0.8) == pytest.approx(0.8)


@pytest.mark.parametrize("average", [0.0, 1.0])
def test_a_one_sided_average_still_gives_a_chance(average: float) -> None:
    assert _script().predict({}, frozenset(), average) == pytest.approx(average, abs=1e-5)


def test_nothing_to_train_or_score_is_an_error() -> None:
    script = _script()
    record = RepairRecord("a", "Lamp", RepairStatus.FIXED, "no power", "GBR", date(2024, 1, 1), None)

    with pytest.raises(BenchmarkError):
        script.score((record,))
    with pytest.raises(BenchmarkError):
        script.score(())


def test_usable_share_leaves_out_blank_notes_and_is_logged(monkeypatch: pytest.MonkeyPatch) -> None:
    script = _script()
    monkeypatch.setattr(script, "current_commit", lambda root: "abc")
    notes = [(date(2024, 1, 1), "no power"), (date(2024, 9, 1), "no power"), (date(2024, 9, 1), "fuse")]
    notes += [(date(2024, 9, 1), ""), (date(2024, 9, 1), " \t ")]
    records = tuple(
        RepairRecord(str(n), "Lamp", RepairStatus.FIXED, text, "GBR", day, None) for n, (day, text) in enumerate(notes)
    )

    result = script._entry("v", script.score(records))["result"]

    assert result["notes"] == 2
    assert result["usable_share"] == 0.5
