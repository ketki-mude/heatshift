"""API keys must never appear in logs, errors or cached files."""

import logging

import httpx
import pytest

from heatshift.ingestion import common

SECRET = "sk-test-secret-value-123"


@pytest.fixture
def captured(monkeypatch):
    """Capture every record that reaches the root logger; restore logger levels afterwards."""
    records = []

    class Collect(logging.Handler):
        def emit(self, record):
            records.append(record.getMessage())

    for name in ("httpx", "httpcore"):
        monkeypatch.setattr(logging.getLogger(name), "level", logging.getLogger(name).level)
    handler = Collect(level=logging.DEBUG)
    logging.getLogger().addHandler(handler)
    yield records
    logging.getLogger().removeHandler(handler)


def request_with_key():
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={}))
    with httpx.Client(transport=transport) as client:
        common.get(client, "https://api.example.test/data", params={"api_key": SECRET})


def test_httpx_info_logs_would_leak_keys(captured):
    """The hazard is real: at INFO level httpx logs the full URL, key included."""
    logging.getLogger("httpx").setLevel(logging.INFO)
    request_with_key()
    assert any(SECRET in line for line in captured)


def test_pipeline_logging_does_not_leak_keys(captured):
    common.configure_logging()  # what `make data` uses
    request_with_key()
    assert not any(SECRET in line for line in captured)


def test_http_errors_do_not_contain_api_keys():
    transport = httpx.MockTransport(lambda request: httpx.Response(403, json={}))
    with httpx.Client(transport=transport) as client, pytest.raises(httpx.HTTPStatusError) as exc:
        common.get(client, "https://api.example.test/data", params={"api_key": SECRET})
    assert SECRET not in str(exc.value)


def test_redact_drops_key_parameters():
    assert common.redact({"api_key": SECRET, "apikey": SECRET, "start": "2024"}) == {
        "start": "2024"
    }
