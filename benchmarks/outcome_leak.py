"""How much the repair notes give away: python benchmarks/outcome_leak.py [--words].

A naive Bayes word model is trained on raw and on cleaned notes and scored on development records. Note text is
never printed or logged; --words prints single common words, for a manual check.
"""

import argparse
import json
import math
import subprocess
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from fix_or_bin.benchmarking import BenchmarkError, append_entry, current_commit, data_version
from fix_or_bin.clues import fault_text, is_usable, words
from fix_or_bin.config import (
    COUNTRY,
    DEVELOPMENT_FROM,
    ITEMS,
    LEAK_AUDIT_MIN_NOTES,
    LEAK_AUDIT_WORDS,
    LEAK_MIN_NOTES,
    LEAK_SMOOTHING,
    LEAK_WEIGHT,
    PROJECT_ROOT,
    SAMPLE_PATH,
)
from fix_or_bin.console import print_error
from fix_or_bin.dataset import load_dataset
from fix_or_bin.loader import DataError, RepairRecord, RepairStatus

RESULTS = PROJECT_ROOT / "benchmarks" / "results.jsonl"
# The log of a chance of exactly 0 or 1 is infinite.
_EDGE = 1e-6


@dataclass(frozen=True)
class Note:
    item: str
    raw: str
    cleaned: str
    fixed: bool


@dataclass(frozen=True)
class Split:
    """Only usable notes, so that both models and the average see the same records."""

    training: tuple[Note, ...]
    development: tuple[Note, ...]
    usable_share: float
    notes: int  # development records with a note, usable or not


@dataclass(frozen=True)
class Scores:
    average: float
    raw: float
    cleaned: float
    usable_share: float
    notes: int
    sample_size: int


def split_notes(records: Sequence[RepairRecord]) -> Split:
    categories = {item.category for item in ITEMS}
    training: list[Note] = []
    development: list[Note] = []
    with_note = 0
    for record in records:
        if record.country != COUNTRY or record.product_category not in categories:
            continue
        if record.status is RepairStatus.UNKNOWN:
            continue
        later = record.event_date >= DEVELOPMENT_FROM
        with_note += later and bool(record.problem.strip())
        cleaned = fault_text(record.problem)
        if is_usable(cleaned):
            note = Note(record.product_category, record.problem, cleaned, record.status is RepairStatus.FIXED)
            (development if later else training).append(note)
    if not training or not development:
        raise BenchmarkError("there are no usable notes to train on or to score")
    missing = {note.item for note in development} - {note.item for note in training}
    if missing:
        raise BenchmarkError(f"there are no usable training notes for: {', '.join(sorted(missing))}")
    return Split(tuple(training), tuple(development), len(development) / with_note, with_note)


def train(examples: Sequence[tuple[frozenset[str], bool]]) -> dict[str, float]:
    """For each common word, how much it shifts the log-odds of "fixed"."""
    notes: Counter[bool] = Counter()
    seen: dict[bool, Counter[str]] = {True: Counter(), False: Counter()}
    for present, fixed in examples:
        notes[fixed] += 1
        seen[fixed].update(present)
    total = seen[True] + seen[False]
    weights = {}
    # Sorted, so that a run never depends on the order of a set.
    for word in sorted(total):
        if total[word] >= LEAK_MIN_NOTES:
            chance = {
                fixed: (seen[fixed][word] + LEAK_SMOOTHING) / (notes[fixed] + 2 * LEAK_SMOOTHING)
                for fixed in (True, False)
            }
            weights[word] = LEAK_WEIGHT * math.log(chance[True] / chance[False])
    return weights


def predict(weights: dict[str, float], present: frozenset[str], average: float) -> float:
    """The chance of "fixed", starting from the item's average."""
    start = min(max(average, _EDGE), 1 - _EDGE)
    score = math.log(start / (1 - start)) + math.fsum(weights.get(word, 0.0) for word in present)
    # Written both ways round, so that a very long note cannot overflow.
    if score >= 0:
        return 1 / (1 + math.exp(-score))
    return math.exp(score) / (1 + math.exp(score))


def score(records: Sequence[RepairRecord]) -> Scores:
    split = split_notes(records)
    averages = _averages(split.training)
    size = len(split.development)
    return Scores(
        average=math.fsum((averages[note.item] - note.fixed) ** 2 for note in split.development) / size,
        raw=_model_score([note.raw for note in split.training], [note.raw for note in split.development], split),
        cleaned=_model_score(
            [note.cleaned for note in split.training], [note.cleaned for note in split.development], split
        ),
        usable_share=split.usable_share,
        notes=split.notes,
        sample_size=size,
    )


def tied_words(records: Sequence[RepairRecord]) -> tuple[list[str], list[str]]:
    """The words in cleaned training notes most tied to "fixed", and to not fixed."""
    training = split_notes(records).training
    examples = [(frozenset(words(note.cleaned)), note.fixed) for note in training]
    counts = Counter(word for present, _ in examples for word in present)
    weights = {word: weight for word, weight in train(examples).items() if counts[word] >= LEAK_AUDIT_MIN_NOTES}
    ranked = sorted(weights, key=lambda word: (-weights[word], word))
    fixed = [word for word in ranked if weights[word] > 0]
    unfixed = [word for word in reversed(ranked) if weights[word] < 0]
    return fixed[:LEAK_AUDIT_WORDS], unfixed[:LEAK_AUDIT_WORDS]


def _averages(training: Sequence[Note]) -> dict[str, float]:
    total = Counter(note.item for note in training)
    fixed = Counter(note.item for note in training if note.fixed)
    return {item: fixed[item] / count for item, count in total.items()}


def _model_score(training_texts: list[str], development_texts: list[str], split: Split) -> float:
    examples = [(frozenset(words(text)), note.fixed) for text, note in zip(training_texts, split.training, strict=True)]
    weights = train(examples)
    averages = _averages(split.training)
    errors = (
        (predict(weights, frozenset(words(text)), averages[note.item]) - note.fixed) ** 2
        for text, note in zip(development_texts, split.development, strict=True)
    )
    return math.fsum(errors) / len(split.development)


def _records() -> tuple[RepairRecord, ...]:
    dataset = load_dataset(SAMPLE_PATH)
    if not dataset.real:
        raise BenchmarkError("there is no prepared data. Run python -m fix_or_bin.prepare first.")
    return dataset.records


def _entry(version: str, scores: Scores) -> dict[str, object]:
    return {
        "date": date.today().isoformat(),
        "commit": current_commit(PROJECT_ROOT),
        "data_version": version,
        "seed": None,  # nothing is random
        "sample_size": scores.sample_size,
        "metric": "Brier score of a word model on UK repair notes, development period (baseline: item average)",
        "baseline": round(scores.average, 4),
        "result": {
            "raw_brier": round(scores.raw, 4),
            "cleaned_brier": round(scores.cleaned, 4),
            "usable_share": round(scores.usable_share, 4),
            "notes": scores.notes,
        },
    }


def _print_words(records: Sequence[RepairRecord]) -> None:
    fixed, unfixed = tied_words(records)
    encoding = sys.stdout.encoding or "ascii"
    for title, found in (("Most tied to fixed:", fixed), ("Most tied to not fixed:", unfixed)):
        print(title)
        for word in found:
            # An older Windows terminal cannot show every letter.
            print(word.encode(encoding, "backslashreplace").decode(encoding))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--words", action="store_true", help="print the words for a manual check; log nothing")
    show_words: bool = parser.parse_args(argv).words
    try:
        # First, so that data from another source is never read.
        version = data_version()
        records = _records()
        if show_words:
            _print_words(records)
        else:
            entry = _entry(version, score(records))
            append_entry(RESULTS, entry)
            print(json.dumps(entry, indent=2))
    except (BenchmarkError, DataError, OSError, subprocess.SubprocessError) as error:
        print_error(f"Error: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
