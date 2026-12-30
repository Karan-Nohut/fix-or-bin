import runpy
import subprocess
import sys
from pathlib import Path

import pytest

from fix_or_bin.cli import main


def test_data_error_output_stays_ascii(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["lamp"], data_path=tmp_path / "donn\u00e9es.csv") == 1

    error = capsys.readouterr().err
    assert error.isascii()
    assert "not found" in error


def test_one_skipped_row_is_singular(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = tmp_path / "records.csv"
    path.write_text(
        "id,data_provider,country,partner_product_category,product_category,product_category_id,brand,"
        "year_of_manufacture,product_age,repair_status,repair_barrier_if_end_of_life,group_identifier,"
        "event_date,problem\nshort\n",
        encoding="utf-8",
    )

    assert main(["lamp"], data_path=path) == 0
    assert "\nSkipped 1 unusable row.\n" in capsys.readouterr().out

    # pytest captures logging, so only a fresh interpreter shows what a person would see.
    done = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys, pathlib, fix_or_bin.cli as c; c.main(['lamp'], pathlib.Path(sys.argv[1]))",
            str(path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert "line 2: wrong number of fields" in done.stderr
    assert "line 2" not in done.stdout


def test_module_entry_point_exits_with_the_code(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "argv", ["fix_or_bin", "fridge"])

    with pytest.raises(SystemExit) as stopped:
        runpy.run_module("fix_or_bin", run_name="__main__")

    assert stopped.value.code == 2
