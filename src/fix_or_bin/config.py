"""Settings."""

import os
from dataclasses import dataclass
from datetime import date
from pathlib import Path

# Below this many known outcomes a percentage would look more certain than it is.
MIN_KNOWN_OUTCOMES = 30

SAMPLE_PATH = Path(__file__).with_name("sample_data.csv")
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# Only records from this country count towards the odds.
COUNTRY = "GBR"
# Records from this date on are the final test data, which only the user may look at.
HELD_BACK_FROM = date(2025, 8, 1)
# Older records are for training; from this date they are development data, used for tuning.
DEVELOPMENT_FROM = date(2024, 8, 1)

# The csv module stops at 128 KB a field by default, and a long problem description must not stop the whole file.
CSV_FIELD_LIMIT = 10_000_000

BENCHMARK_SEED = 20261230
BENCHMARK_QUICK_RUNS = 4
BENCHMARK_FULL_RUNS = 20

# The word model that measures how much the notes give away.
LEAK_MIN_NOTES = 10
LEAK_SMOOTHING = 3
LEAK_WEIGHT = 0.5
# For the manual check of what cleaned notes still say.
LEAK_AUDIT_WORDS = 40
LEAK_AUDIT_MIN_NOTES = 20


@dataclass(frozen=True)
class Source:
    url: str
    file_name: str
    sha256: str
    size: int
    records: int


_SOURCE_FILE = "OpenRepairData_v0.3_aggregate_202607_eee.csv"
# Pinned to one commit, so the file cannot change under us.
_SOURCE_COMMIT = "d1b2ab5a7b05c96645f5d4afec7951fc912639e1"

SOURCE = Source(
    url=f"https://media.githubusercontent.com/media/openrepair/data/{_SOURCE_COMMIT}/{_SOURCE_FILE}",
    file_name=_SOURCE_FILE,
    sha256="c1362071b53405619e1fa89f8a0b6d0c6ebdfec71b6002e3458223654a29a157",
    size=80_391_622,
    records=416_282,
)


def prepared_path() -> Path:
    """Where the prepared real data lives. The variable lets tests keep away from it."""
    chosen = os.environ.get("FIX_OR_BIN_DATA")
    return Path(chosen) if chosen else PROJECT_ROOT / "data" / "repairs.csv"


def companion_path(prepared: Path) -> Path:
    return prepared.with_suffix(".meta.json")


@dataclass(frozen=True)
class Item:
    name: str
    category: str


ITEMS = (
    Item("lamp", "Lamp"),
    Item("vacuum", "Vacuum"),
    Item("laptop", "Laptop"),
    Item("toaster", "Toaster"),
    Item("kettle", "Kettle"),
)
