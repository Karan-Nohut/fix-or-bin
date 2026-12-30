import json
from pathlib import Path

import pytest

from fix_or_bin.benchmarking import BenchmarkError, append_entry, data_version
from fix_or_bin.config import SOURCE, companion_path, prepared_path


def test_an_entry_is_one_added_line(tmp_path: Path) -> None:
    path = tmp_path / "results.jsonl"
    path.write_text('{"old": 1}\n', encoding="utf-8")

    append_entry(path, {"new": 2})

    assert path.read_text(encoding="utf-8") == '{"old": 1}\n{"new": 2}\n'


def _prepare(meta: object) -> None:
    prepared = prepared_path()
    prepared.parent.mkdir(parents=True)
    prepared.write_text("x", encoding="utf-8")
    companion_path(prepared).write_text(json.dumps(meta), encoding="utf-8")


def test_data_version_names_the_source_and_record_count() -> None:
    _prepare({"source_sha256": SOURCE.sha256, "records": 7})

    assert data_version() == f"{SOURCE.sha256}, 7 records, held back from 2025-08-01"


def test_no_prepared_data_is_an_error() -> None:
    with pytest.raises(BenchmarkError, match="prepare"):
        data_version()


@pytest.mark.parametrize(
    ("meta", "message"), [([1], "damaged"), ({"source_sha256": "0", "records": 1}, "pinned source")]
)
def test_unusable_companion_is_an_error(meta: object, message: str) -> None:
    _prepare(meta)

    with pytest.raises(BenchmarkError, match=message):
        data_version()
