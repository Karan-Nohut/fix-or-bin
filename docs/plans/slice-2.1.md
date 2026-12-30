# Slice 2.1: remove words that give away the outcome

**Status:** approved on 30 December 2026 as part of the milestone 2 plan (slices 2.1 to 2.3).
**Goal:** turn a volunteer's repair note into only what the owner could have said before the repair. Search and predictions in later slices use this text, never the raw note.
**Metric:** how much a simple word model gains from the notes, before and after cleaning (Brier score, lower is better).
**Not included:** search, new app output, dependencies, downloads. The app's output does not change.

## Why

Notes often hold the symptom, then the repair: "No power - replaced fuse". A prototype showed that most of what a word model seems to learn from raw notes comes from reading the answer. The logged results are in `benchmarks/results.jsonl`.

Removing single words is not enough: "replaced fuse" would leave "fuse". So the whole part of the note is dropped.

## Data used

UK records for the five items with a note and a known outcome. The word list was built only from records before 1 August 2024 (training). The leak is measured on 1 August 2024 to 31 July 2025 (development). Held-back records are never used.

## Behaviour

New module `src/fix_or_bin/clues.py`:

- `fault_text(note: str) -> str` splits the note into parts, drops every part that contains a give-away word, and joins the rest with `. `. It returns `""` if nothing is left.
- Parts end at `.`, `;`, `,`, `!`, `?`, brackets, a line break, a hyphen or slash with spaces on both sides, and the words `but` and `so`. A hyphen or full stop inside a word or number does not split it (`on-off`, `2.5`).
- Matching ignores case and is on whole words. Spaces are tidied. The words that remain are not changed.
- The test for the list is: could the owner have said this before the repair? So `dead` stays, as in "completely dead". Every form of a give-away word counts (`replace`, `replaced`, `replacing`).
- A full stop between two letters splits (`power.replaced`). En and em dashes with spaces around them split like a hyphen.
- `is_usable(text: str) -> bool` is true when at least two words remain. A word is text between spaces with at least one letter, so `on-off` is one word.
- The give-away list lives in `clues.py`, grouped and explained: what was done (cleaned, replaced, fitted, soldered...), how it ended (now working, fixed, beyond repair...), what is needed next (needs, new, parts, buy, order...), and event talk (advised, owner, return, next time, tested, PAT...).
- Must be fast on odd input: 10 MB of any text in about 10 seconds, with no regex blow-up. The slowest of six awkward texts took 7.4 s. The automatic test uses 1 MB with a 3 s limit, a tenth of its first version on both counts, because the 10 MB version took most of the test run's time.

| Note | `fault_text` |
|---|---|
| `No power - replaced fuse.` | `No power` |
| `Toast won't stay down. Electro magnet not energising.` | `Toast won't stay down. Electro magnet not energising` |
| `NEW SSD WINDOWS 10 INSTALLED CLEANED.` | (empty) |
| `Broken switch. On/off switch not working. Replaced switch.` | `Broken switch. On/off switch not working` |
| `Burning smell. Cannot fix, suggested to contact professional repair.` | `Burning smell` |
| `Not working but now fixed` | `Not working` |

Dates for the split go in `config.py`: `DEVELOPMENT_FROM = date(2024, 8, 1)`.

New benchmark `benchmarks/outcome_leak.py`, which uses the prepared real data and refuses to run without it, like `response_time.py`:

- Trains the same naive Bayes word model twice on training notes: raw and cleaned. Scores both, and the item's average success rate, on the same usable development notes.
- Logs one entry in `benchmarks/results.jsonl`: date, commit, data version, seed (`null`, as nothing is random), sample size, metric, baseline (item average) and result: raw score, cleaned score, share of notes still usable. No note text is ever printed or logged.
- Parts shared by the two benchmark scripts live in `src/fix_or_bin/benchmarking.py`, so each script still runs on its own. `response_time.py` must log the same fields as before.
- `--words` prints, for a manual audit, the 40 words in cleaned training notes most tied to each outcome, with counts of at least 20. Single words only.

## Pass or fail

1. All four checks pass, with at least 80% coverage.
2. The table above, and further made-up notes, give exactly the expected text.
3. No give-away word is ever left in the output, for any input.
4. At least 70% of development notes are still usable.
5. Cleaned notes keep at most one third of the raw notes' gain over the item average.
6. The manager reads the `--words` list and finds only faults, parts and symptoms, or records the exceptions.
7. The benchmark never uses a record from 1 August 2025 or later, and never trains on development records.
8. The app's output and response time do not change.

## Limits

- "Fixed" here includes "Repairable" and "End of life" as not fixed. Later slices decide how to show all three.
- Notes with nothing left after cleaning are fixed more often than others, so later results from cleaned notes describe a slightly different group. Later slices must say how many were left out.
- A diagnosis such as "element broken" may have been made during the repair. An owner might not know it. Real-owner testing (milestone 5) checks this.

## Word audit and reviews, 30 December 2026

- **Audit (check 6):** after two rounds of additions, the remaining words are mostly faults, parts and symptoms, such as "burnt", "element", "blocked" and "frayed". Exceptions kept because owners also use them: "bent", "set", "place", "last", "ran", "probably", "failed".
- **Trade-off:** `can't`, `cannot` and `could` are mostly repair talk ("cannot open"), so they stay in the list. This also drops some symptoms ("cannot turn on").
- **Volunteer findings remain.** "Element", "board" or "frayed" may have been found during the repair. Results from these notes must be labelled as repair-record results.

- **Timing:** one response time run was slower (2.468 s) because a review ran at the same time. Run alone, it was 2.339 s, against the 2.322 s baseline. The app does not use the new code yet.
- **Still missing:** "reseated", "rebuilt", "renewed", "rectified", "unjammed", "freed", "o.k" and "P.A.T". Slice 2.2 adds them.

Slices 2.2 and 2.3 must:
- never pass what an owner types through `fault_text`, because "cannot turn on" would become empty;
- score every method on all records with a known outcome, using the item's average where a note is unusable, and report coverage by item. Repairs with unusable notes succeeded more often than the rest, so leaving them out would skew the results. Slice 2.3 must measure and log this;
- never use "the cleaned note is empty" as a signal;
- check that near-identical notes on both sides of the date split don't inflate results. The data review found exact duplicates. Slice 2.3 must measure and log how many.

## Steps

1. Tester writes failing tests. Coder builds. Manager checks and audits the words.
2. Python review and `ecc:mle-reviewer`, then lead review.
