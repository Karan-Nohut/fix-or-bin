"""Acceptance tests for slice 2.1 (docs/plans/slice-2.1.md). Only the public interface is used.

Every note and record here is made up.
"""

import importlib
import json
import os
import random
import re
import shutil
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from test_first_odds import ITEMS, ROOT, _row
from test_real_uk_records import _companion, _config, _put_prepared

SCRIPT = ROOT / "benchmarks" / "outcome_leak.py"
RESULTS = ROOT / "benchmarks" / "results.jsonl"
SEED = 20261230

Rows = list[dict[str, str]]


def _clues() -> ModuleType:
    # Imported inside each test so that every test fails on its own while the module is missing.
    return importlib.import_module("fix_or_bin.clues")


def _fault(note: str) -> str:
    return str(_clues().fault_text(note))


# --- The plan's table ---

TABLE = [
    ("No power - replaced fuse.", "No power"),
    (
        "Toast won't stay down. Electro magnet not energising.",
        "Toast won't stay down. Electro magnet not energising",
    ),
    ("NEW SSD WINDOWS 10 INSTALLED CLEANED.", ""),
    (
        "Broken switch. On/off switch not working. Replaced switch.",
        "Broken switch. On/off switch not working",
    ),
    ("Burning smell. Cannot fix, suggested to contact professional repair.", "Burning smell"),
    ("Not working but now fixed", "Not working"),
]


@pytest.mark.parametrize(("note", "expected"), TABLE)
def test_the_table_in_the_plan(note: str, expected: str) -> None:
    assert _fault(note) == expected


# --- Further notes: each give-away group, capitals, separators ---

FURTHER = [
    # What was done.
    ("Flickering light. Cleaned contacts.", "Flickering light"),
    ("Loose wire; soldered it back", "Loose wire"),
    ("Kettle leaks water, fitted a seal", "Kettle leaks water"),
    ("Crackling sound. Resoldered joint.", "Crackling sound"),
    # How it ended.
    ("Motor smells of burning. Beyond repair.", "Motor smells of burning"),
    ("Screen stays black! Now working!", "Screen stays black"),
    ("Cuts out after a minute. Fixed.", "Cuts out after a minute"),
    ("Completely dead. Cable frayed near plug", "Completely dead. Cable frayed near plug"),
    # What is needed next.
    ("Won't switch on, needs a fuse", "Won't switch on"),
    ("Hinge snapped. Owner to buy one.", "Hinge snapped"),
    ("Belt slipping. Parts on order.", "Belt slipping"),
    # Event talk.
    ("Fan rattles. Advised to come back next time.", "Fan rattles"),
    ("PAT tested ok. Lead gets warm", "Lead gets warm"),
    ("Will return (next time) ? No suction", "No suction"),
    # Capitals.
    ("LOOSE WIRE. REPLACED PLUG.", "LOOSE WIRE"),
    ("no heat. FiXeD", "no heat"),
    ("Leaks water BUT NOW WORKING", "Leaks water"),
    ("Sparks from base SO Replaced it", "Sparks from base"),
    # Nothing left.
    ("Cleaned and soldered. Now working.", ""),
    ("Beyond repair", ""),
    ("DEAD", "DEAD"),
    # A hyphen or full stop inside a word or number does not split.
    ("On-off switch sticks", "On-off switch sticks"),
    ("Gets hot after 2.5 hours. Cleaned.", "Gets hot after 2.5 hours"),
    ("Replaced 2.5 amp fuse", ""),
    ("Replaced on-off switch", ""),
    # "but" and "so" only as whole words.
    ("Button sticks in socket", "Button sticks in socket"),
    ("Soft sound from the butt joint", "Soft sound from the butt joint"),
    # Give-away words only as whole words.
    ("Border of screen cracked", "Border of screen cracked"),
    ("Paint pattern peeling", "Paint pattern peeling"),
    ("News channel frozen", "News channel frozen"),
    # Spaces.
    ("  Motor   smells  of burning  ", "Motor smells of burning"),
    ("Loose wire   .   Replaced plug   .   No heat  ", "Loose wire. No heat"),
    # Other languages and letters.
    ("\u017bar\u00f3wka miga, replaced bulb", "\u017bar\u00f3wka miga"),
    ("L'interrupteur est cass\u00e9", "L'interrupteur est cass\u00e9"),
    ("\u041d\u0435 \u0432\u043a\u043b\u044e\u0447\u0430\u0435\u0442\u0441\u044f", None),
    ("\u96fb\u6e90\u304c\u5165\u3089\u306a\u3044", None),
    # Symptoms that must survive untouched.
    ("won't switch on", None),
    ("motor smells of burning", None),
    ("loose wire", None),
    ("leaks water", None),
]


@pytest.mark.parametrize(("note", "expected"), FURTHER)
def test_further_made_up_notes(note: str, expected: str | None) -> None:
    assert _fault(note) == (note if expected is None else expected)


SEPARATORS = [
    ";",
    ",",
    "!",
    "?",
    ". ",
    "\n",
    "\r\n",
    " - ",
    " / ",
    " but ",
    " so ",
    " BUT ",
    " So ",
]


@pytest.mark.parametrize("separator", SEPARATORS, ids=repr)
def test_each_separator_ends_a_part(separator: str) -> None:
    note = f"No power{separator}replaced fuse{separator}loose wire"

    assert _fault(note) == "No power. loose wire"


@pytest.mark.parametrize("brackets", ["()", "[]"])
def test_brackets_end_a_part(brackets: str) -> None:
    opening, closing = brackets

    assert _fault(f"No power {opening}replaced fuse{closing} loose wire") == "No power. loose wire"
    assert _fault(f"Replaced fuse {opening}no power{closing}") == "no power"


@pytest.mark.parametrize("note", ["", "   ", " \t\r\n ", "...", " - ", ".;,!?()", "but", " so "])
def test_nothing_to_keep_gives_an_empty_string(note: str) -> None:
    assert _fault(note) == ""


# --- Properties over many combinations ---

FAULTS = [
    "No power",
    "Won't switch on",
    "Motor smells of burning",
    "Loose wire",
    "Leaks water",
    "Flickers when moved",
    "On-off switch sticks",
    "Cuts out after 2.5 minutes",
    "Lid hinge cracked",
    "\u017bar\u00f3wka miga",
]
# Each entry is one part, and each holds a give-away word named in the plan.
REPAIRS = [
    "cleaned the contacts",
    "Replaced fuse",
    "fitted a plug",
    "SOLDERED joint",
    "resoldered lead",
    "now working",
    "Fixed",
    "beyond repair",
    "needs a belt",
    "new element",
    "parts on the way",
    "buy a bulb",
    "order a seal",
    "advised accordingly",
    "owner informed",
    "will return",
    "see you next time",
    "tested ok",
    "PAT passed",
]
GIVE_AWAY = re.compile(
    r"\b(cleaned|replaced|fitted|soldered|resoldered|now working|fixed|beyond repair|needs|new|parts|buy|order"
    r"|advised|owner|return|next time|tested|pat)\b",
    re.IGNORECASE,
)


def test_repair_phrases_never_survive_and_faults_always_do() -> None:
    fault_text = _clues().fault_text
    chooser = random.Random(SEED)
    for _ in range(2_000):
        faults = chooser.sample(FAULTS, chooser.randint(0, 3))
        repairs = chooser.sample(REPAIRS, chooser.randint(1, 3))
        parts = [*faults, *repairs]
        chooser.shuffle(parts)
        note = parts[0]
        for part in parts[1:]:
            note += chooser.choice(SEPARATORS) + part

        result = fault_text(note)

        assert result == ". ".join(part for part in parts if part in faults), repr(note)


def _soup(chooser: random.Random) -> str:
    words = [word for phrase in (*FAULTS, *REPAIRS) for word in phrase.split()]
    extras = [
        *SEPARATORS,
        " ",
        " ",
        " ",
        " ",
        "   ",
        "\t",
        "(",
        ")",
        "[",
        "]",
        " -",
        "- ",
        "/",
        "-",
        ".",
        "2.5",
        "\u00e9",
    ]
    pieces: list[str] = []
    for _ in range(chooser.randint(0, 25)):
        word = chooser.choice(words)
        pieces.append(chooser.choice([word, word.upper(), word.lower()]))
        pieces.append(chooser.choice(extras))
    return "".join(pieces)


def test_no_give_away_word_is_left_and_a_second_run_changes_nothing() -> None:
    fault_text = _clues().fault_text
    chooser = random.Random(SEED)
    for _ in range(5_000):
        note = _soup(chooser)

        result = fault_text(note)

        assert not GIVE_AWAY.search(result), f"{note!r} gave {result!r}"
        assert fault_text(result) == result, repr(note)


# --- is_usable ---


@pytest.mark.parametrize(
    ("text", "usable"),
    [
        ("", False),
        ("   ", False),
        ("fuse", False),
        ("  fuse  ", False),
        ("2.5", False),
        ("2 5", False),
        ("fan 2", False),
        ("fan - !", False),
        ("no power", True),
        ("a b", True),
        ("fan2 stuck", True),
        ("fan 2 stuck", True),
        ("power. noise", True),
        ("Won't switch on", True),
        ("\u043d\u0435\u0442 \u043f\u0438\u0442\u0430\u043d\u0438\u044f", True),
        ("\u96fb\u6e90 \u6545\u969c", True),
    ],
)
def test_usable_means_at_least_two_words_with_a_letter(text: str, usable: bool) -> None:
    assert _clues().is_usable(text) is usable


# --- Speed ---

# A tenth of the plan's 10 MB, with a tenth of the time. Slowness that grows faster than the text still fails.
ONE_MB = 1_000_000
AWKWARD_UNITS = [
    "a",
    " ",
    ".",
    "-",
    " -",
    " / ",
    "\n",
    "a-",
    "a.",
    "x ",
    "now ",
    "beyond ",
    "next ",
    "replaced ",
    "(so ",
]
# Run in a new process, so that a blow-up ends in a failure instead of hanging the whole test run.
TIMER = (
    "import sys, time; from fix_or_bin.clues import fault_text; "
    "unit = sys.argv[1].encode().decode('unicode_escape'); size = int(sys.argv[2]); "
    "note = (unit * (size // len(unit) + 1))[:size]; "
    "started = time.perf_counter(); fault_text(note); print(time.perf_counter() - started)"
)


@pytest.mark.parametrize("unit", AWKWARD_UNITS, ids=repr)
def test_a_megabyte_of_awkward_text_is_quick(unit: str) -> None:
    _clues()
    escaped = unit.encode("unicode_escape").decode()

    done = subprocess.run(
        [sys.executable, "-c", TIMER, escaped, str(ONE_MB)], capture_output=True, text=True, timeout=90
    )

    assert done.returncode == 0, done.stderr
    # The plan says a few seconds for 10 MB. The limit is generous so that a slow CI machine is not a failure.
    assert float(done.stdout) < 3


# --- Config ---


def test_development_date_is_in_config() -> None:
    config = _config()

    assert date(2024, 8, 1) == config.DEVELOPMENT_FROM
    assert config.DEVELOPMENT_FROM < config.HELD_BACK_FROM


# --- The benchmark ---

# A copy of the benchmarks in a made-up project, so that no run here can reach the real results log. The script's
# folder goes on sys.path, as it does for "python benchmarks/outcome_leak.py", so that shared parts can be imported.
LAUNCH = (
    "import runpy, sys; from pathlib import Path; import fix_or_bin.config as config; "
    "config.PROJECT_ROOT = Path(sys.argv[1]); sys.argv = sys.argv[2:]; "
    "sys.path.insert(0, str(Path(sys.argv[0]).parent)); "
    "runpy.run_path(sys.argv[0], run_name='__main__')"
)

# Made-up words that cannot turn up by chance in a message or a log entry.
HUM = "zorbling vexit flumph"
RATTLE = "quivvet plonk grindle"
NOTE_WORDS = tuple(f"{HUM} {RATTLE}".split())

TRAINING_DAY = "2024-07-31"
DEVELOPMENT_DAYS = ("2024-08-01", "2025-07-31")


def _notes(prefix: str, note: str, status: str, count: int, day: str, **fields: str) -> Rows:
    """This many records for each of the five items."""
    return [
        _row(
            f"{prefix}-{item}-{n}",
            status,
            item.capitalize(),
            **{"problem": note, "event_date": day, **fields},
        )
        for item in ITEMS
        for n in range(count)
    ]


def _put_pinned(rows: Rows) -> None:
    _put_prepared(rows)
    meta = {"records": len(rows), "source_sha256": _config().SOURCE.sha256}
    _companion().write_text(json.dumps(meta), encoding="utf-8")


def _run(tmp_path: Path, *arguments: str) -> tuple[subprocess.CompletedProcess[str], Path]:
    assert SCRIPT.is_file(), "benchmarks/outcome_leak.py does not exist"
    project = tmp_path / "project"
    shutil.copytree(
        ROOT / "benchmarks",
        project / "benchmarks",
        ignore=shutil.ignore_patterns("results.jsonl", "__pycache__"),
        dirs_exist_ok=True,
    )
    before = RESULTS.read_bytes() if RESULTS.exists() else None

    done = subprocess.run(
        [sys.executable, "-c", LAUNCH, str(project), str(project / "benchmarks" / SCRIPT.name), *arguments],
        env={
            **os.environ,
            "GIT_DIR": str(ROOT / ".git"),
            "GIT_WORK_TREE": str(ROOT),
            "PYTHONIOENCODING": "utf-8",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )

    assert (RESULTS.read_bytes() if RESULTS.exists() else None) == before, "the real results log was changed"
    assert "Traceback" not in done.stderr, done.stderr
    return done, project / "benchmarks" / "results.jsonl"


def _entry(tmp_path: Path, rows: Rows) -> dict[str, Any]:
    _put_pinned(rows)
    done, log = _run(tmp_path)
    assert done.returncode == 0, done.stderr
    (line,) = log.read_text(encoding="utf-8").splitlines()
    for text in (done.stdout, done.stderr, line):
        for word in NOTE_WORDS:
            assert word not in text.lower(), "note text was printed or logged"
    entry: dict[str, Any] = json.loads(line)
    return entry


def _scores(entry: dict[str, Any]) -> tuple[float, float, float]:
    """Raw score, cleaned score and usable share, found by the words the plan uses for them."""
    found = []
    for word in ("raw", "clean", "usable"):
        (value,) = [value for key, value in entry["result"].items() if word in key.lower()]
        found.append(float(value))
    return found[0], found[1], found[2]


@pytest.mark.parametrize("arguments", [(), ("--words",)], ids=["benchmark", "words"])
def test_benchmark_refuses_to_run_without_prepared_data(tmp_path: Path, arguments: tuple[str, ...]) -> None:
    done, log = _run(tmp_path, *arguments)

    assert done.returncode != 0
    assert "prepare" in (done.stdout + done.stderr).lower()
    assert not log.exists()


def _agreeing() -> Rows:
    """Both periods follow the same pattern, so a model that learns anything beats the item average."""
    rows: Rows = []
    for name, day in (("train", TRAINING_DAY), ("dev", DEVELOPMENT_DAYS[0])):
        rows += _notes(f"{name}h", HUM, "Fixed", 10, day)
        rows += _notes(f"{name}r", RATTLE, "End of life", 10, day)
    return rows


def test_benchmark_logs_one_entry_with_the_planned_fields(tmp_path: Path) -> None:
    rows = _agreeing()

    entry = _entry(tmp_path, rows)

    assert set(entry) >= {"date", "commit", "data_version", "seed", "sample_size", "metric", "baseline", "result"}
    assert date.fromisoformat(entry["date"])
    assert re.match(r"[0-9a-f]{40}", entry["commit"])
    assert _config().SOURCE.sha256 in entry["data_version"]
    assert f"{len(rows)} records" in entry["data_version"]
    assert entry["seed"] is None
    assert entry["sample_size"] == 100
    assert "brier" in entry["metric"].lower()
    assert entry["baseline"] == pytest.approx(0.25, abs=0.001)
    raw, cleaned, usable = _scores(entry)
    # The control for the next test: the model does learn from training notes.
    assert raw < 0.1
    assert cleaned < 0.1
    assert usable == pytest.approx(1.0)


def test_benchmark_trains_before_the_development_date_and_scores_from_it(tmp_path: Path) -> None:
    # Training: humming is fixed and rattling is not. Development says the opposite, and is four times larger, so a
    # model that had trained on it too would score well.
    rows = [
        *_notes("th", HUM, "Fixed", 5, TRAINING_DAY),
        *_notes("tr", RATTLE, "Repairable", 5, TRAINING_DAY),
    ]
    for day in DEVELOPMENT_DAYS:
        rows += _notes(f"dh-{day}", HUM, "End of life", 5, day)
        rows += _notes(f"dr-{day}", RATTLE, "Fixed", 15, day)

    entry = _entry(tmp_path, rows)

    assert entry["sample_size"] == 200
    # The average from training is one half. An average that saw development records would give less than 0.25.
    assert entry["baseline"] == pytest.approx(0.25, abs=0.001)
    raw, cleaned, _ = _scores(entry)
    assert raw > 0.5
    assert cleaned > 0.5


def test_benchmark_scores_raw_and_cleaned_notes_on_the_usable_ones(tmp_path: Path) -> None:
    # Only the repair tells the outcomes apart, so cleaning must remove all the skill.
    rows: Rows = []
    for name, day in (("train", TRAINING_DAY), ("dev", DEVELOPMENT_DAYS[1])):
        rows += _notes(f"{name}f", f"{HUM} - replaced fuse", "Fixed", 20, day)
        rows += _notes(f"{name}n", f"{HUM} - beyond repair", "End of life", 20, day)
    day = DEVELOPMENT_DAYS[0]
    # Not usable: nothing, or one word, is left.
    rows += _notes("empty", "replaced fuse", "Fixed", 5, day)
    rows += _notes("short", "zorbling. Fixed", "Fixed", 5, day)
    # Not part of the data at all.
    rows += _notes("unknown", HUM, "Unknown", 7, day)
    rows += _notes("foreign", HUM, "Fixed", 7, day, country="DEU")
    rows += [_row(f"mic-{n}", "Fixed", "Microwave", problem=HUM, event_date=day) for n in range(9)]

    entry = _entry(tmp_path, rows)

    assert entry["sample_size"] == 200
    raw, cleaned, usable = _scores(entry)
    assert raw < 0.1
    assert cleaned == pytest.approx(0.25, abs=0.01)
    assert entry["baseline"] == pytest.approx(0.25, abs=0.001)
    assert usable == pytest.approx(0.8, abs=0.001)


@pytest.mark.parametrize("arguments", [(), ("--words",)], ids=["benchmark", "words"])
@pytest.mark.parametrize("day", ["2025-08-01", "2026-03-17"])
def test_benchmark_refuses_held_back_records(tmp_path: Path, day: str, arguments: tuple[str, ...]) -> None:
    _put_pinned([*_agreeing(), _row("late-1", problem=HUM, event_date=day)])

    done, log = _run(tmp_path, *arguments)

    assert done.returncode != 0
    assert "held" in done.stderr.lower() or "damaged" in done.stderr.lower()
    for word in NOTE_WORDS:
        assert word not in (done.stdout + done.stderr).lower()
    assert not log.exists()


def _words_out(tmp_path: Path, rows: Rows) -> str:
    _put_pinned(rows)
    done, log = _run(tmp_path, "--words")
    assert done.returncode == 0, done.stderr
    assert not log.exists(), "--words must log nothing"
    return done.stdout.lower()


def _said(word: str, out: str) -> bool:
    return re.search(rf"\b{word}\b", out) is not None


def test_words_prints_single_words_from_cleaned_training_notes(tmp_path: Path) -> None:
    rows = [
        *_notes("th", f"{HUM} - replaced gizmosnatch", "Fixed", 6, TRAINING_DAY),
        *_notes("tr", RATTLE, "End of life", 6, TRAINING_DAY),
        # 19 in total, one short of the minimum.
        *[_row(f"rare-{n}", problem="rarefrob noise", event_date=TRAINING_DAY) for n in range(19)],
        *_notes("dev", "devonlyword hiss", "Fixed", 10, DEVELOPMENT_DAYS[0]),
    ]

    out = _words_out(tmp_path, rows)

    for word in NOTE_WORDS:
        assert _said(word, out), f"{word} is in 30 cleaned training notes"
    for word in ("gizmosnatch", "replaced", "rarefrob", "devonlyword", "hiss"):
        assert not _said(word, out), word
    words = HUM.split() + RATTLE.split()
    for first in words:
        for second in words:
            assert f"{first} {second}" not in out, "only single words may be printed"


def test_words_prints_at_most_40_for_each_outcome(tmp_path: Path) -> None:
    letters = "abcdefghijklmnopqrstuvwxyz"
    fixed = [f"vq{letters[n // 26]}{letters[n % 26]}" for n in range(45)]
    unfixed = [f"xj{letters[n // 26]}{letters[n % 26]}" for n in range(45)]
    rows: Rows = []
    for status, words in (("Fixed", fixed), ("End of life", unfixed)):
        for word in words:
            rows += _notes(word, f"{word} {word}", status, 5, TRAINING_DAY)
    rows += _notes("dev", "hum noise", "Fixed", 2, DEVELOPMENT_DAYS[0])

    out = _words_out(tmp_path, rows)

    assert sum(_said(word, out) for word in fixed) == 40
    assert sum(_said(word, out) for word in unfixed) == 40


# --- The app does not change ---


def test_app_output_for_a_sample_item_is_unchanged() -> None:
    done = subprocess.run([sys.executable, "-m", "fix_or_bin", "lamp"], capture_output=True, text=True, timeout=60)

    expected = [
        "Lamp",
        "Fixed: 24 of 40 (60%)",
        "Repairable, but not fixed: 10 of 40 (25%)",
        "End of life: 6 of 40 (15%)",
        "Unknown outcome: 4 (left out of the percentages)",
        "Why end-of-life items could not be repaired: not enough data (6 reasons recorded, at least 30 needed).",
        "Based on 44 repair records: sample data, made up for testing, not real repairs.",
        "Data format: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0.",
    ]
    assert (done.returncode, done.stdout) == (0, "\n".join(expected) + "\n"), done.stderr
