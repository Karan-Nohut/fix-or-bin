"""Keep only what an owner could have said before a repair.

Notes often give the symptom and then the repair: "No power - replaced fuse". Dropping only the word "replaced"
would leave "fuse", which still gives the answer away, so the whole part of the note is dropped.
"""

import re
from collections.abc import Iterator

# The test for each word: does it mostly describe the repair or its result, not something the owner saw before it?
# Every form is written out, because stems also catch parts and faults ("cleaner", "attachment", "scraping").
# Also listed: "no issues" and "safety check" are results, "re" is left over from "re soldered", an SSD is what
# volunteers fitted, and "suspect" and "seen" are a volunteer's diagnosis.
# Left out on purpose, because owners use them for symptoms: time ("next time" is caught by "next"), enough, set,
# place, correctly, failed, ran, and part names such as motherboard, element and motor. "issue" (singular) stays
# allowed. Also left out as parts, faults or history: assembly, attachment, bent, cleaner, fit, fitting, fixture,
# made, removable, adjustable, clear and resetting; and these forms: rewind and rewound (a cable reel), supply and
# supplies (a part), resets, take and takes, give and gives, use and using, unglued and detached.
# can't, cannot and could stay listed as they are mostly repair talk, at the cost of some symptoms ("cannot turn
# on"). So fault_text is for repair notes only: an owner's own query must not be passed through it.
_DONE = """
    clean cleans cleaned cleaning reclean recleans recleaned recleaning uncleanable
    replace replaces replaced replacing replacement replacements replaceable unreplaceable irreplaceable
    swap swaps swapped swapping swappable
    fix fixes fixed fixing refix refixes refixed refixing unfixed
    repair repairs repaired repairing repairer repairers repairable unrepaired mend mends mended mending mendable
    install installs installed installing installation reinstall reinstalls reinstalled reinstalling
    uninstall uninstalls uninstalled uninstalling instal instals instaled instaling instul instuled
    solder solders soldered soldering resolder resolders resoldered resoldering
    unsolder unsolders unsoldered unsoldering desolder desolders desoldered desoldering
    fitted refit refits refitted refitting wired rewire rewires rewired rewiring
    glue glues glued gluing reglue reglues reglued regluing
    tighten tightens tightened tightening retighten retightens retightened retightening
    assemble assembles assembled assembling reassemble reassembles reassembled reassembling reassembly
    disassemble disassembles disassembled disassembling disassembly
    attach attaches attached attaching reattach reattaches reattached reattaching
    connected reconnect reconnects reconnected reconnecting
    adjust adjusts adjusted adjusting adjustment adjustments readjust readjusts readjusted readjusting
    unblock unblocks unblocked unblocking clears cleared clearing remove removes removed removing removal
    change changes changed changing bypass bypasses bypassed bypassing shorten shortens shortened shortening
    straighten straightens straightened straightening
    lubricate lubricates lubricated lubricating lubrication relubricate relubricates relubricated relubricating
    oiled oiling reoiled ssd done reset restore restores restored restoring upgrade upgrades upgraded upgrading
    supplied add adds added adding donate donates donated donating update updates updated updating
    put puts putting used find finds finding found opened taken took
    dismantle dismantles dismantled dismantling
"""
_ENDED = """
    now worked works sorted improve improves improved improving resolve resolves resolved resolving unresolved
    solve solves solved solving unsolved succeed succeeds succeeded success successful successfully ok okay
    fine good fixable unfixable unmendable beyond economic economical uneconomic uneconomical uneconomically
    irreparable irreparably irrepairable unrepairable unable cannot can't cant could couldn't couldnt possible
"""
_NEXT = """
    new need needs needed needing require requires required requiring requirement spare spares part parts
    order orders ordered ordering reorder reorders reordered reordering buy buys buying bought purchase
    purchases purchased purchasing source sources sourced sourcing available expensive dispose disposes
    disposed disposing disposal recycle recycles recycled recycling recyclable scrap scraps scrapped scrapping
    return returns returned returning bring brings bringing brought next
"""
_EVENT = """
    advise advises advised advising advice suggest suggests suggested suggesting suggestion suggestions
    recommend recommends recommended recommending recommendation recommendations owner owners manufacturer
    manufacturers guarantee guarantees guaranteed warranty warranties try tries tried trying test tests tested
    testing retest retests retested retesting untested pat check checks checking checked recheck rechecks
    rechecked rechecking safety issues seen suspect suspects suspected suspecting diagnose diagnoses diagnosed
    diagnosing diagnosis diagnostic diagnostics given inform informs informing informed re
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
            # A full stop left at either end, as in "2.so", would split on a second run.
            tidy = " ".join(part.split()).strip(". ")
            if tidy:
                yield tidy


def _gives_away(part: str) -> bool:
    # One word at a time, so that a huge part is never copied into a list.
    for match in _WORD.finditer(part):
        word = match.group().lower().replace("\u2019", "'")
        if word in _GIVE_AWAY:
            return True
        # "owner's" is still the owner. Only the start counts, or the "re" of "they're" would match.
        if "'" in word and word.partition("'")[0] in _GIVE_AWAY:
            return True
    return False
