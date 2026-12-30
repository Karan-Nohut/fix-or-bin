# Fix or Bin

Describe a broken household item and see how often similar items were really repaired, why some repairs failed, and where to go next.

**Status:** first slice. A command line tool shows repair odds from made-up sample data; there is no real data yet. See the [requirements](.claude/prds/fix-or-bin.prd.md).

## Try it
After setting up the environment (see [Run the checks](#run-the-checks)), run:

```
python -m fix_or_bin lamp
```

The items are lamp, vacuum, laptop, toaster and kettle. **The numbers are made up** for testing. They are not real repairs, so do not use them to decide anything.

## Why
Guides explain how to repair things, but rarely how likely a repair is to work. Fix or Bin will answer that using recorded outcomes from community repair events, starting with lamps, vacuums, laptops, toasters and kettles in London.

## How it is built
Work happens in small pull requests. Each one needs tests, a benchmark against a simple baseline, and review. The rules are in [CLAUDE.md](CLAUDE.md).

After cloning, turn on the commit message check:

```
git config core.hooksPath .githooks
```

## Run the checks
You need Python 3.11 or newer and [uv](https://docs.astral.sh/uv/). Install the tools into `.venv`:

```
uv sync
```

Warning: if the environment variable `UV_PROJECT_ENVIRONMENT` is set, `uv sync` replaces the environment at that path, so clear it first.

Turn the environment on. In Windows PowerShell:

```
.venv\Scripts\Activate.ps1
```

On Mac or Linux:

```
source .venv/bin/activate
```

Then run all four. Each one must pass:

```
python -m ruff format --check .
python -m ruff check .
python -m mypy src
python -m pytest --cov=src --cov-fail-under=80
```

## Data
Real repair records will come from the [Open Repair Alliance](https://openrepair.org/), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). They are not stored in this repository. The small sample file here uses the same columns, but every record in it is made up.
