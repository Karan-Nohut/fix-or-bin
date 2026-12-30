# Slice 1.2: odds from real UK repairs

**Status:** approved by the user on 30 December 2026, including holding back the newest year.

**Goal:** `python -m fix_or_bin lamp` shows how often lamps were really fixed at UK community repair events.

**Metric:** response time, measured over 4 runs per item (20 in total) in the quick benchmark. This is the first working version, so it sets the baseline. Accuracy cannot be measured until there is a prediction to test.

**Not included:** reasons repairs failed, web page, search, predictions, agents.

## Source

- Open Repair Alliance, `OpenRepairData_v0.3_aggregate_202607_eee.csv`, licensed CC BY-SA 4.0
- Pinned to commit `d1b2ab5a7b05c96645f5d4afec7951fc912639e1`, so the file cannot change under us. It was already corrected once, on 17 October 2026.
- Expected size 80,391,622 bytes, SHA-256 `c1362071b53405619e1fa89f8a0b6d0c6ebdfec71b6002e3458223654a29a157`
- Expected records: 416,282, from the publisher's README

## Keeping the final test data away from agents

The source is released once a year, in October. The next release is due around October 2027, too late for the two-week goal. So there are two tests:

| Test | Records | When |
|---|---|---|
| Held-back test | Current file, events from 1 August 2025 to 31 July 2026 | End of a milestone, run by the user |
| Clean test | New events in the next release | After it is published, run by the user |

The held-back test is good but not perfect: early analysis for the PRD already used the whole file. Any result from it must say so.

How it works:
1. Agents write and test the download command using small made-up files only.
2. **Only the user runs it on the real file.** They choose the held-back folder when they run it, so its location is not in the code.
3. The full download is saved in the user's folder, never in the project. The command checks the fingerprint, then writes older records to `data/`, which git ignores. Held-back records and rejected rows stay in the user's folder.
4. It deletes the full file, even if a later step fails.
5. For held-back records it shows only how many there are. Nothing about their items, outcomes or text is printed or logged.
6. Agents never download the source file themselves, because it contains the held-back records.

Later slices split the older records again: up to 31 July 2024 for training, and 1 August 2024 to 31 July 2025 for development.

## No records lost

The command stops with an error, and writes neither file, unless all of these hold:

1. The fingerprint matches.
2. A separate count, which looks for lines that start with a record id and does not use the CSV reader, equals 416,282.
3. Older records + held-back records + rejected rows equals the same number.
4. No loaded field contains a line that looks like the start of another record. This catches stray quotes that merge rows.
5. No more than 1% of rows are rejected. Rejected rows are saved in the user's folder and counted by reason, never shown. They could all come from one group, so the user can check them later.

Each output file is read back and counted before the command reports success.

## What the user sees

The numbers below only show the layout.

```
Lamp
Fixed: 24 of 40 (60%)
Repairable, but not fixed: 10 of 40 (25%)
End of life: 6 of 40 (15%)
Unknown outcome: 4 (left out of the percentages)
Based on 44 UK repair records from community repair events, up to 31 July 2025.
Volunteers did these repairs, so your own result may differ.
Data: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0. Filtered to UK records by Fix or Bin.
```

## Public interface

Everything in slice 1.1 stays, unless changed here. The acceptance tests use only this section and the slice 1.1 interface.

**Settings, `fix_or_bin.config`**
- `Source`: frozen dataclass with `url: str`, `file_name: str`, `sha256: str`, `size: int`, `records: int`. `SOURCE` holds the values above.
- `HELD_BACK_FROM = date(2025, 8, 1)`. Records from this date on are held back.
- `PROJECT_ROOT: Path`
- `prepared_path() -> Path`: the environment variable `FIX_OR_BIN_DATA` if set, otherwise `data/repairs.csv` in the project. Tests set the variable, so real data on the PC never affects them.

**Loader:** `RepairRecord` also has `country: str` and `event_date: date`.

**Showing odds, `fix_or_bin.cli.main(argv=None, data_path=SAMPLE_PATH)`**
- If the file at `prepared_path()` exists, it is used, with the real wording. Otherwise `data_path` is used, with the sample wording.
- "Based on" and the outcome counts cover `GBR` records only.
- The prepared file has a companion with the same name ending `.meta.json`: `{"records": <int>, "source_sha256": <str>, "sha256": <str, of the prepared file>, "held_back_from": "2025-08-01", "rejected": {<reason>: <int>}}`. The app needs only `records` and `source_sha256`. The prepared file counts as damaged if the companion is missing or unreadable, the record count differs, any row is rejected, or any record is dated on or after `HELD_BACK_FROM`. Then the exit code is 1, stdout is empty, and stderr contains `damaged` and `prepare`.
- Real wording, replacing the last two sample lines. The date is the day before `HELD_BACK_FROM`:

```
Based on 44 UK repair records from community repair events, up to 31 July 2025.
Volunteers did these repairs, so your own result may differ.
Data: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0. Filtered to UK records by Fix or Bin.
```

- Sample wording is unchanged from slice 1.1.

**Preparing data, `python -m fix_or_bin.prepare <held-back folder>`**
- `fix_or_bin.prepare.main(argv: list[str] | None = None, source: Source = SOURCE, fetch: Callable[[str, Path], None] = download) -> int`
- `fetch(url, destination)` saves the file and raises `OSError` on failure. Tests pass a fake one.
- The older records go to `prepared_path()` plus its companion.
- The given folder, created if needed, gets `held_back.csv`, `held_back.meta.json` (`records`, `source_sha256`, `sha256`, `held_back_from`) and `rejected.csv`. `rejected.csv` has the source header and every rejected row, and is written even if there are none.
- Both files keep every source column and value unchanged, as UTF-8.
- The full download is saved in the given folder as `download.partial`. A leftover one from a killed run is deleted at the start.
- Output files are written under temporary names, read back, then renamed. After any failure, no new or partial file remains, and an older prepared file is left as it was.

| Case | Exit code | stderr contains |
|---|---|---|
| No folder given, or more than one | 2 | `held-back folder` |
| Folder inside the project, or inside any git repository | 2 | `outside the project` |
| Any of the three output files already exists there | 2 | `already exists` |
| Download fails | 1 | `download` |
| Wrong size or fingerprint | 1 | `fingerprint` |
| Separate count differs from `source.records` | 1 | `count`, and both numbers |
| Kept + held back + rejected differs | 1 | `add up`, and both totals |
| A field contains the start of another record | 1 | `merged` |
| More than 1% rejected | 1 | `rejected` |
| Items with no UK records among the older ones | 1 | the name of every such item |
| Disk full or file not writable | 1 | `write` |

The three exit-code-2 cases are checked before anything is downloaded. Checks run in the table's order, except that `merged` is checked before `add up`, because it explains the cause better.

A message on stderr says the download has started. Interrupting a rebuild at any point must never leave the app without a prepared file when there was one before.

On success, stdout shows the number of kept, held-back and rejected records, rejected counts by reason, and the number of kept UK records for each item. No output or log ever contains row contents, or anything about held-back records except their number.

**Benchmark, `python benchmarks/response_time.py`:** times the whole command for each item and appends one line to `benchmarks/results.jsonl` with `date`, `commit`, `data_version`, `seed`, `sample_size`, `metric`, `baseline` and `result`. It refuses to run without prepared data, or if the companion's `source_sha256` is not that of `SOURCE`. The quick version, 4 runs per item, is the default and takes about a minute. The full version, `--runs 20`, is for the end of a milestone. They are logged as different metrics, and the entry also names the split date and the type of machine.

## Rules

- A record start is a line beginning with an id and a comma, with or without quotes around the id. An id is letters, `-` or `_`, then digits, such as `abc-123`, `abc_123` or `Ab_cd-123`. The joiner is required, so that an error code such as `E18,` at the start of a line in a problem description isn't counted.
- The first real run (30 December 2026) found 0 record starts, because the plan had assumed `abc-123` only. Nothing was saved. If the count is wrong again, the error also gives the `id` column's position and the most common id shapes among records before `HELD_BACK_FROM`: letters become `a`, digits become `9`, repeats are joined. It never shows an id. This is the one exception to "no row contents".
- Only records with country `GBR` count towards the odds. Records from other countries stay in the file, so they can be compared later.
- With no prepared file, the tool uses the made-up sample and says "sample data", as now. With a damaged prepared file it stops with an error. It never swaps in the sample silently.
- The minimum of 30 known outcomes still applies.
- Dates, the source address and the fingerprint live in config.
- No new dependencies. Tests use no network and no real records.

## Pass or fail

1. All four checks pass, with at least 80% coverage.
2. Only `GBR` records count. The same records from another country change nothing.
3. Records dated 31 July 2025 go to the older file. Records dated 1 August 2025 go to the held-back file.
4. Each of the five "no records lost" rules has a test that breaks it and sees the command stop, with neither file written.
5. The full download is deleted after success and after failure.
6. Held-back contents never appear in output, logs or error messages. Only the count does.
7. The command refuses a held-back folder inside the project, and refuses to overwrite existing held-back data.
8. Real results show the record count, "UK", the end date, the limits and the credit. They never say "sample data".
9. Sample results still say "sample data" and never look like real ones.
10. A missing prepared file, a damaged one, a failed download and a full disk each give a clear message.
11. Git contains no real records.
12. After the user's run, the five items' counts match a separate count made without the app's code.
13. Response time is in `benchmarks/results.jsonl`, with the sample size.

## Changes to slice 1.1

- The sample's 30 German, French and Polish records become `GBR`, and six new foreign records are added that must be ignored. The displayed sample numbers stay the same.
- Two acceptance tests change because the user chose UK records only: the one expecting every country to count, and the one expecting 198 sample rows. The tester changes them, not the coder.

## Checked and not checked

- **Checked:** column names, the four outcomes, the date format, and that the pinned link answers with the right size.
- **Checked after the user's run on 30 December 2026:** the published count is exact, no older row was rejected, and every older id has the form `abc_123`. The prepared file holds 319,368 records up to 31 July 2025, of which 85,577 are from the UK.
- **UK records per item, matching a separate count made without the app's code:** lamp 7,405, vacuum 6,833, laptop 5,353, toaster 2,869, kettle 2,353.

If an item name does not match, the odds would wrongly say "not enough data". So the command also stops if any of the five items has no UK records.

## Steps

1. Tester writes failing tests. Coder builds. Manager checks.
2. Reviews: Python, plus `ecc:mle-reviewer` for the data split and `ecc:security-reviewer` for the download.
3. The user runs one command. It downloads about 80 MB.
4. Manager checks the real counts and response time using the older records only.
5. Lead review, then ask before pushing.
