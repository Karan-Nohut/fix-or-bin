"""Shared protection for every test."""

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def no_prepared_data(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Real data on this PC must never affect a test. Subprocesses inherit the variable."""
    monkeypatch.setenv("FIX_OR_BIN_DATA", str(tmp_path / "no-prepared-data" / "repairs.csv"))
