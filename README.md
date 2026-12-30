# Fix or Bin

Describe a broken household item and see how often similar items were really repaired, why some repairs failed, and where to go next.

**Status:** planning. Nothing is usable yet. See the [requirements](.claude/prds/fix-or-bin.prd.md).

## Why
Guides explain how to repair things, but rarely how likely a repair is to work. Fix or Bin will answer that using recorded outcomes from community repair events, starting with lamps, vacuums, laptops, toasters and kettles in London.

## How it is built
Work happens in small pull requests. Each one needs tests, a benchmark against a simple baseline, and review. The rules are in [CLAUDE.md](CLAUDE.md).

After cloning, turn on the commit message check:

```
git config core.hooksPath .githooks
```

## Data
Repair records come from the [Open Repair Alliance](https://openrepair.org/), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). The data is not stored in this repository.
