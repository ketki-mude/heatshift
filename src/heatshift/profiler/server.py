"""Talking to the running vLLM server: version, served models, and Prometheus `/metrics`.

The server's own counters are a cross-check on the client-side measurements: the number of
running and waiting requests shows whether the batch size really was held, and the token
counters give server-side throughput. Metric names are configurable (config/profile.toml), so a
rename in a later vLLM version is a config change.
"""

from __future__ import annotations

import math
import re
import threading
import time
from collections.abc import Callable

import httpx

_LINE = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)(\{[^}]*\})?\s+(\S+)")


def parse_prometheus(text: str) -> dict[str, float]:
    """Sum every sample of each metric name over its label sets (comments ignored)."""
    totals: dict[str, float] = {}
    for line in text.splitlines():
        if not line or line.startswith("#"):
            continue
        m = _LINE.match(line)
        if not m:
            continue
        try:
            value = float(m.group(3))
        except ValueError:
            continue
        if math.isnan(value):
            continue
        totals[m.group(1)] = totals.get(m.group(1), 0.0) + value
    return totals


def server_version(client: httpx.Client) -> str:
    r = client.get("/version")
    r.raise_for_status()
    return str(r.json().get("version", "unknown"))


def served_models(client: httpx.Client) -> list[str]:
    r = client.get("/v1/models")
    r.raise_for_status()
    return [m["id"] for m in r.json().get("data", [])]


def scrape(client: httpx.Client) -> dict[str, float]:
    r = client.get("/metrics")
    r.raise_for_status()
    return parse_prometheus(r.text)


class MetricsPoller:
    """Polls `/metrics` every `interval_s` in a background thread; keeps the chosen metrics."""

    def __init__(
        self,
        base_url: str,
        names: dict[str, str],
        interval_s: float = 0.5,
        clock: Callable[[], float] = time.monotonic,
        transport: httpx.BaseTransport | None = None,
    ):
        self.base_url, self.names, self.interval_s, self.clock = base_url, names, interval_s, clock
        self.transport = transport
        self.rows: list[dict] = []
        self.errors: list[str] = []
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def _poll(self, client: httpx.Client) -> None:
        t = self.clock()
        try:
            values = scrape(client)
            self.rows.append({"t": t, **{key: values.get(n) for key, n in self.names.items()}})
        except Exception as exc:
            self.errors.append(repr(exc))

    def _run(self) -> None:
        with httpx.Client(base_url=self.base_url, timeout=5.0, transport=self.transport) as c:
            while not self._stop.is_set():
                self._poll(c)
                self._stop.wait(self.interval_s)
            self._poll(c)  # a final scrape, so the samples cover the whole window

    def start(self) -> MetricsPoller:
        self._thread = threading.Thread(target=self._run, name="metrics-poller", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> list[dict]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()
        return self.rows
