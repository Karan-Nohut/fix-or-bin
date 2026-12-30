"""Keep only what an owner could have said before a repair.

Notes often give the symptom and then the repair: "No power - replaced fuse". Dropping only the word "replaced"
would leave "fuse", which still gives the answer away, so the whole part of the note is dropped.
"""

import re
from collections.abc import Iterator

# The test for each word: does it mostly describe the repair or its result, not something the owner saw before it?
# Every form is written out, because stems also catch parts and faults ("cleaner", "attachment", "scraping").
# Left out for that reason: assembly, attachment, bent, cleaner, donated, failed, fit, fitting, fixture, issues,
# made, ran, removable, adjustable, clear, resetting and time ("next time" is caught by "next").
_DONE = """
    clean cleans cleaned cleaning replace replaces replaced replacing replacement replacements swapped
    fix fixes fixed fixing repair repairs repaired repairing repairer repairers repairable mended
    install installs installed installing installation instal instaled instaling instul instuled
    solder solders soldered soldering resolder resoldered resoldering resolders
    reinstall reinstalls reinstalled reinstalling refitted
    fitted wired rewire rewires rewired rewiring glue glues glued gluing tighten tightens tightened tightening
    assemble assembles assembled assembling reassemble reassembles reassembled reassembling reassembly
    attach attaches attached attaching reattach reattaches reattached reattaching
    connected reconnect reconnects reconnected reconnecting adjust adjusts adjusted adjusting adjustment
    adjustments unblock unblocks unblocked unblocking cleared clearing remove removes removed removing removal
    change changes changed changing bypass bypasses bypassed bypassing shorten shortens shortened shortening
    straighten straightens straightened straightening lubricate lubricates lubricated lubricating lubrication
    oiled reset restore restores restored restoring upgrade upgrades upgraded upgrading
    supplied added updated put used found opened taken took dismantle dismantles dismantled dismantling
"""
_ENDED = """
    now worked works sorted improved resolve resolved solve solved success successful successfully
    ok okay fine good fixable beyond economic economical uneconomic uneconomical uneconomically
    irreparable irrepairable unrepairable unable cannot can't cant could couldn't couldnt possible
"""
_NEXT = """
    new need needs needed needing require requires required requiring requirement spare spares part parts
    order orders ordered ordering buy buys buying bought purchase purchases purchased purchasing
    source sources sourced sourcing available expensive dispose disposes disposed disposing disposal
    recycle recycles recycled recycling scrap scrapped scrapping return returns returned returning
    bring brings bringing next
"""
_EVENT = """
    advise advises advised advising advice suggest suggests suggested suggesting suggestion suggestions
    recommend recommends recommended recommending recommendation recommendations owner owners
    manufacturer manufacturers guarantee warranty try tries tried trying test tests tested testing pat
    checked diagnose diagnoses diagnosed diagnosing diagnosis diagnostic diagnostics given informed
"""
GIVE_AWAY_GROUPS: dict[str, tuple[str, ...]] = {
    "what was done": tuple(_DONE.split()),
    "how it ended": tuple(_ENDED.split()),
    "what is needed next": tuple(_NEXT.split()),
    "event talk, said at or after the repair event": tuple(_EVENT.split()),
}
_GIVE_AWAY = frozenset(word for group in GIVE_AWAY_GROUPS.values() for word in group)

# A full stop between two letters ends a part, but one inside a number or code such as 2.5 or E.5 does not.
# No pattern here has nested repeats, so none can blow up on odd input.
_BREAK = re.compile(
    r"[;,!?()\[\]{}\r\n\v\f\x85\u2028\u2029\u2026]"
    r"|\.(?!(?<=\d\.)[^\W_]|(?<=[^\W_]\.)\d)"
    r"|(?<![\w-])(?:but|so)(?![\w-])",
    re.IGNORECASE,
)
# Applied to each part, so that a dash at the start or end of one counts as spaced. Without that, a second run
# over the joined text would split differently.
_DASH = re.compile(r"(?<!\S)(?:[-\u2013\u2014]+|/)(?!\S)")
_WORD = re.compile(r"[^\W_]+(?:['\u2019][^\W_]+)*")


def words(text: str) -> list[str]:
    """Lower case, with the typographic apostrophe written as a plain one."""
    return [match.group().lower().replace("\u2019", "'") for match in _WORD.finditer(text)]


def fault_text(note: str) -> str:
    """The parts of the note that give nothing away, joined with ". ", or "" if there are none."""
    return ". ".join(part for part in _parts(note) if not _gives_away(part))


def is_usable(text: str) -> bool:
    """At least two words, where a word holds a letter."""
    return sum(any(char.isalpha() for char in word) for word in text.split()) >= 2


def _parts(note: str) -> Iterator[str]:
    for chunk in _BREAK.split(note):
        for part in _DASH.split(chunk):
            tidy = " ".join(part.split())
            if tidy:
                yield tidy


def _gives_away(part: str) -> bool:
    # One word at a time, so that a huge part is never copied into a list.
    for match in _WORD.finditer(part):
        word = match.group().lower().replace("\u2019", "'")
        if word in _GIVE_AWAY:
            return True
        # "owner's" is still the owner.
        if "'" in word and not _GIVE_AWAY.isdisjoint(word.split("'")):
            return True
    return False
