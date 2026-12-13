"""Shared pytest fixtures isolating test storage and report exports."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_runtime_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """Route default SQLite DB and report exports to tmp_path during test execution."""
    monkeypatch.setenv("TMS_DB_PATH", str(tmp_path / "test_tms.db"))
    monkeypatch.setenv("TMS_REPORTS_DIR", str(tmp_path / "reports"))
