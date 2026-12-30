# Slice 1.3: why repairs failed

**Status:** approved on 30 December 2026.
**Goal:** below the odds, show the recorded reasons "end of life" items could not be repaired. This is the last part of milestone 1 that the command-line app needs.
**Metric:** response time. Baseline: 95th percentile 2.322 s (20 warm runs, real repair records).
**Not included:** advice, search, predictions, web page, any new download.

## What the data says

Counted in the older UK records only (up to 31 July 2025), without the app's code:

| Item | End of life | Reason recorded |
|---|---|---|
| Lamp | 680 | 277 |
| Vacuum | 1,187 | 539 |
| Laptop | 842 | 255 |
| Toaster | 999 | 479 |
| Kettle | 1,013 | 505 |

- About half the reasons are blank, so the app always shows how many it is based on.
- Only "end of life" records have a reason. "Repairable" ones never do, and the app says so.

## Behaviour

`RepairRecord` gets one new field, `barrier: Barrier | None`, from `repair_barrier_if_end_of_life`. `Barrier` is an enum in `loader.py`, in this order:

`Spare parts not available`, `Spare parts too expensive`, `No way to open product`, `Repair information not available`, `Lack of equipment`, `Product too worn out`, `Other reason`

- Spaces around the value are ignored. Blank means `None`: no reason recorded. It is never counted as a reason.
- Any other text becomes `Other reason`. The record still counts towards the odds. The loader logs how many there were in one line containing `unrecognised repair_barrier_if_end_of_life` and the number, never the text.
- A reason on a record that is not "End of life" is ignored: the loader sets `barrier` to `None` and logs nothing.
- The log line is left out when there is nothing to report. The literal text `Other reason` is a normal value, not an unrecognised one.
- Only UK records count, as for the odds.

These lines come straight after the `Unknown outcome` line. Everything else in the output stays the same:

```
Why end-of-life items could not be repaired (reason recorded for 277 of 680):
- Spare parts not available: 85 of 277 (31%)
- Product too worn out: 70 of 277 (25%)
No reasons are recorded for repairable items that were not fixed.
```

- Most common first. Ties keep the enum's order. Reasons with no records are left out.
- Percentages use the existing rounding rule.
- With fewer than 30 recorded reasons (`MIN_KNOWN_OUTCOMES`), these lines are replaced by one:
  `Why end-of-life items could not be repaired: not enough data (6 reasons recorded, at least 30 needed).` With exactly one, it says `1 reason recorded`.
- If there are too few known outcomes to show odds, nothing about reasons is shown.
- Output stays plain ASCII.

## Pass or fail

1. All four checks pass, with at least 80% coverage.
2. The reason counts for all five items match a separate count made without the app's code.
3. The output always shows how many "end of life" records had a reason. Blanks are never counted as a reason.
4. 29 recorded reasons gives "not enough data". 30 gives percentages.
5. The odds, totals and credit from slice 1.2 do not change.
6. An unrecognised reason is counted as `Other reason` and logged without its text, and the record is kept.
7. Reasons on other outcomes or from other countries change nothing.
8. The quick benchmark is logged. Its 95th percentile is no more than 10% above the baseline, or the cause is explained.

## Changes to earlier tests

Tests that compare the whole output must expect the new lines. The tester updates only those expectations. The user approved this output change with the slice.

## Steps

1. Tester writes failing tests. Coder builds. Manager checks.
2. Python review, then lead review.
