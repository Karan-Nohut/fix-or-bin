# Fix or Bin

Describe a broken household item and see how often similar items were really repaired, why some repairs failed, and where to go next.

**Status:** early. A command line tool shows repair odds, and why end-of-life items could not be repaired, from UK community repair records once you have prepared the data. Without it, the numbers are made up. See the [requirements](.claude/prds/fix-or-bin.prd.md).

## Try it
After setting up the environment (see [Run the checks](#run-the-checks)), run:

```
python -m fix_or_bin lamp
```

The items are lamp, vacuum, laptop, toaster and kettle. Until you prepare the real data, **the numbers are made up** for testing. The output then says "sample data". They are not real repairs, so do not use them to decide anything.

## Prepare the real data
Choose a folder for the held-back records. It must be outside the project and outside any git repository, somewhere coding agents do not work. Then run:

```
python -m fix_or_bin.prepare <held-back folder>
```

It downloads about 80 MB from the Open Repair Alliance into that folder, checks that the file is complete and unchanged, and splits it:

- records up to 31 July 2025 go to `data/` in the project, which git ignores, and the tool uses the UK ones
- newer records go to `held_back.csv` in your folder
- rows it could not use go to `rejected.csv` in your folder, so you can check them

The newest year is held back as a final test of later predictions, so it must not be seen while they are being built. Do not share the contents of that folder. The downloaded file is deleted afterwards. If a run is interrupted (window closed, power cut), `download.partial` can be left in the folder: delete it.

Existing files are never overwritten. To prepare the data again, use a new, empty subfolder of your held-back folder.

To time the tool once the data is ready, run `python benchmarks/response_time.py` (about a minute), or add `--runs 20` for the full version.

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
Real repair records come from the [Open Repair Alliance](https://openrepair.org/), licensed under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). They are not stored in this repository. The tool shows UK records only. The small sample file here uses the same columns, but every record in it is made up.
