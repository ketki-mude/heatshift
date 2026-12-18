"""Shared test fixtures."""

import datetime as dt

import httpx
import pytest

from heatshift.config import Window
from heatshift.ingestion.common import Context


@pytest.fixture
def isolated_data_dir(tmp_path, monkeypatch):
    """Point data/ at a temporary folder so tests never touch real downloads."""
    monkeypatch.setenv("HEATSHIFT_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture
def small_window():
    """Two local days; the analysis 'week' is one day with 24 h lookahead."""
    return Window(
        start=dt.date(2024, 7, 15),
        end=dt.date(2024, 7, 16),
        analysis_start=dt.date(2024, 7, 15),
        analysis_days=1,
        lookahead_hours=24,
    )


@pytest.fixture
def offline_ctx():
    """A Context whose HTTP client fails any request (unit tests must not use the network)."""

    def refuse(request):
        raise AssertionError(f"unexpected network call to {request.url.host}")

    with httpx.Client(transport=httpx.MockTransport(refuse)) as client:
        yield Context(client=client)
