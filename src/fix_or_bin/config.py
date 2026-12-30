"""Settings."""

from dataclasses import dataclass
from pathlib import Path

# Below this many known outcomes a percentage would look more certain than it is.
MIN_KNOWN_OUTCOMES = 30

SAMPLE_PATH = Path(__file__).with_name("sample_data.csv")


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
