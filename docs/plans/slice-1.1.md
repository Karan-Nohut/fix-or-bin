# Slice 1.1: working checks and the first odds

**Goal:** `python -m fix_or_bin lamp` shows how often lamps were fixed, using a small made-up sample labelled "sample data".

**Metric:** none. The data is made up, so it cannot measure accuracy.

**Not included:** real data, failure reasons, web page, search, predictions, agents.

## Acceptance checks

1. All four checks in `CLAUDE.md` pass, with at least 80% coverage. Existing files count too.
2. Lamp, vacuum, laptop, toaster and kettle match the hand-worked table below.
3. "Repairable" is shown separately and never counted as fixed.
4. Unknown outcomes are left out of percentages, but their number is shown.
5. Fewer than 30 known outcomes shows "not enough data" and no percentage.
6. Microwave, empty input or an unknown item gives a clear message, no odds and no crash.
7. Bad rows are counted and logged. A missing file or column gives a clear error.
8. Non-English text loads correctly.
9. Results show the record count, "sample data" and the Open Repair Alliance credit.
10. Tests need no network or GPU. Git contains no raw data or secrets.
11. A GitHub workflow runs the same four commands on every PR.

## Public interface

The acceptance tests use only what is in this section.

- `fix_or_bin.cli.main(argv: list[str] | None = None, data_path: Path = SAMPLE_PATH) -> int` prints the answer and returns the exit code. `argv` excludes the program name; `None` means use `sys.argv[1:]`.
- `python -m fix_or_bin <item>` calls it. There is no option for choosing another file, because every result is labelled "sample data".
- `fix_or_bin.loader.load_records(path: Path) -> LoadResult`
  - `LoadResult.records`: tuple of `RepairRecord`; `LoadResult.rejected`: int
  - `RepairRecord` has at least `id: str`, `product_category: str`, `status: RepairStatus`, `problem: str`
  - `fix_or_bin.loader.DataError` is raised for a file that cannot be used
- `fix_or_bin.loader.RepairStatus` is an enum whose values are `Fixed`, `Repairable`, `End of life`, `Unknown`.
- The sample is `src/fix_or_bin/sample_data.csv`.

## Output

Odds, on stdout, exit code 0:

```
Lamp
Fixed: 24 of 40 (60%)
Repairable, but not fixed: 10 of 40 (25%)
End of life: 6 of 40 (15%)
Unknown outcome: 4 (left out of the percentages)
Based on 44 repair records: sample data, made up for testing, not real repairs.
Data format: Open Repair Alliance (https://openrepair.org), CC BY-SA 4.0.
```

Fewer than 30 known outcomes, on stdout, exit code 0. The last two lines are the same as above:

```
Lamp
Not enough data: 29 repairs with a known outcome, at least 30 needed.
Unknown outcome: 5
```

If rows were rejected, both forms add `Skipped 3 unusable rows.` before the "Based on" line. The number covers the whole file.

Messages, on stderr, with nothing on stdout:

| Case | Exit code | Must contain |
|---|---|---|
| Item contains "microwave" | 2 | `microwave` and `dangerous` |
| No argument, empty or only spaces | 2 | `Type an item` and the five item names |
| Any other item | 2 | `don't cover that item` and the five item names |
| File missing | 1 | `not found` and the file name |
| Column missing | 1 | `missing column` and the column name |
| File is not UTF-8 | 1 | `UTF-8` |

Messages do not repeat what the person typed. Output is plain ASCII, so it cannot crash an older Windows terminal.

## Rules

- Item names ignore capitals and surrounding spaces. Only the five singular names count; several words are joined with a space.
- The item is checked before the data is loaded.
- Percentages are whole numbers, with halves rounded up. They may not add up to 100.
- The minimum of 30 lives in one config module.
- The file must have all of these columns; extra ones are allowed: `id, data_provider, country, partner_product_category, product_category, product_category_id, brand, year_of_manufacture, product_age, repair_status, repair_barrier_if_end_of_life, group_identifier, event_date, problem`
- A file that repeats a column name cannot be used: the error contains `repeated column` and the name. Otherwise one column would silently replace the other.
- Ids are compared exactly, so `a` and `a ` are different records.
- A row is rejected if its `id` or `product_category` is empty, its `id` was already used by an accepted row, its `repair_status` is not one of the four values, its `event_date` is not a real `YYYY-MM-DD` date, or it has the wrong number of fields.
- Each rejected row is logged as a warning with its line number and reason, never its contents. The total is logged too.
- The five items match the `product_category` values `Lamp`, `Vacuum`, `Laptop`, `Toaster` and `Kettle` exactly. Slice 1.2 must check these against the real data.
- `repair_status` must match exactly, including capitals. An `id` or `product_category` of only spaces counts as empty.
- Blank lines are ignored. A completely empty file is reported as missing its columns.
- With one rejected row, the line reads `Skipped 1 unusable row.`
- A valid row for another product, such as a microwave, is loaded but never shown.
- Records from every country are counted. Whether that helps UK items is an open question in the PRD.
- UTF-8 with or without a byte-order mark works.

## Sample, worked out by hand

| Item | Fixed | Repairable | End of life | Known | Unknown | All records | Percentages |
|---|---|---|---|---|---|---|---|
| Lamp | 24 | 10 | 6 | 40 | 4 | 44 | 60, 25, 15 |
| Vacuum | 20 | 15 | 10 | 45 | 3 | 48 | 44, 33, 22 |
| Laptop | 18 | 12 | 6 | 36 | 6 | 42 | 50, 33, 17 |
| Toaster | 21 | 3 | 6 | 30 | 0 | 30 | 70, 10, 20 |
| Kettle | 8 | 6 | 18 | 32 | 2 | 34 | 25, 19, 56 |

198 rows, no bad rows. Mostly `GBR`, with a few German, French and Polish records written in those languages. Every value is invented: ids start `sample-`, and `data_provider` and `group_identifier` say `Sample`. No real people, groups or notes.
