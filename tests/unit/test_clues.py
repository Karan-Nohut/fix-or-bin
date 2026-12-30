import random

import pytest

from fix_or_bin.clues import GIVE_AWAY_GROUPS, fault_text, words
from fix_or_bin.config import BENCHMARK_SEED


@pytest.mark.parametrize("apostrophe", ["'", "\u2019"])
def test_either_apostrophe_is_understood(apostrophe: str) -> None:
    assert fault_text(f"No heat. Can{apostrophe}t open it. Owner{apostrophe}s spare") == "No heat"
    assert fault_text(f"Won{apostrophe}t switch on") == f"Won{apostrophe}t switch on"


@pytest.mark.parametrize("dash", ["-", "\u2013", "\u2014", "--"])
def test_a_spaced_dash_splits(dash: str) -> None:
    assert fault_text(f"No power {dash} replaced fuse") == "No power"


@pytest.mark.parametrize(
    "note", ["No power.replaced fuse", "No power\u2026replaced fuse", "- No power\n- replaced fuse"]
)
def test_other_ways_of_ending_a_part(note: str) -> None:
    assert fault_text(note) == "No power"


@pytest.mark.parametrize("note", ["Draws 2.5 amps", "Error E.5 shown", "Model 3.a hums"])
def test_a_full_stop_beside_a_digit_does_not_split(note: str) -> None:
    assert fault_text(note) == note


@pytest.mark.parametrize(
    "note",
    [
        "Vacuum cleaner is dead",
        "Brush assembly jammed",
        "Attachment keeps falling off",
        "Light fitting flickers",
        "Bent pin on plug",
        "Made a loud bang",
        "Scraping noise",
        "Cuts out all the time",
        "Power issue",
        "Not enough suction",
        "Plug not set in place correctly",
        "Motherboard element and motor",
        "They're loose",
        "Motor failed",
    ],
)
def test_fault_and_part_names_survive(note: str) -> None:
    assert fault_text(note) == note


@pytest.mark.parametrize(
    "word",
    "donated issues check checks checking safety done re ssd seen suspect suspects suspected".split(),  # noqa: SIM905
)
def test_repair_and_event_talk_is_dropped(word: str) -> None:
    assert fault_text(f"No power. {word.upper()} unit") == "No power"


def test_re_soldered_leaves_nothing_behind() -> None:
    assert fault_text("No power, re soldered") == "No power"


def test_no_word_is_listed_twice() -> None:
    listed = [word for group in GIVE_AWAY_GROUPS.values() for word in group]

    assert len(listed) == len(set(listed))
    assert "dead" not in listed


def test_words_are_lower_case_with_plain_apostrophes() -> None:
    assert words("Won\u2019t HEAT, on-off 2.5") == ["won't", "heat", "on", "off", "2", "5"]


@pytest.mark.parametrize(
    "word",
    """unfixable unfixed refix swap swaps swapping swappable refit refits refitting mend mends mending unmendable
    retest retests retested retesting untested replaceable irreplaceable update updates updating donate donates
    donating irreparably unrepaired reclean recleans recleaned recleaning uninstalled desoldered unsoldered reglued
    retightened disassembled readjusted relubricated reoiled rechecked reordered add adds adding find finds finding
    put puts putting inform informs brought resolves unresolved solves unsolved improves succeeded clears
    suspecting recyclable guaranteed warranties""".split(),  # noqa: SIM905
)
def test_other_forms_of_listed_words_are_dropped(word: str) -> None:
    assert fault_text(f"No power. {word} unit") == "No power"


@pytest.mark.parametrize(
    "note",
    [
        "Cable will not rewind",
        "Takes ages to heat",
        "Gives a shock",
        "Keeps resetting and resets",
        "No power supply",
        "Came unglued",
        "Handle detached",
    ],
)
def test_forms_that_owners_use_survive(note: str) -> None:
    assert fault_text(note) == note


@pytest.mark.parametrize(
    ("note", "expected"),
    [
        ("Draws 2.so", "Draws 2"),
        ("Draws 2.but hums", "Draws 2. hums"),
        ("so.5 amps", "5 amps"),
        ("Error E.so . 2.so.", "Error E. 2"),
    ],
)
def test_a_second_run_changes_nothing(note: str, expected: str) -> None:
    assert fault_text(note) == expected
    assert fault_text(expected) == expected


def test_a_second_run_changes_nothing_on_mixed_punctuation() -> None:
    chooser = random.Random(BENCHMARK_SEED)
    pieces = ["a", "2", " ", ".", "-", "/", " - ", "so", "but", ",", "E", "_", "'"]
    for _ in range(20_000):
        note = "".join(chooser.choices(pieces, k=chooser.randint(0, 12)))

        result = fault_text(note)

        assert fault_text(result) == result, repr(note)
