"""Shared helpers for the ingestion steps: HTTP, downloads, API keys, provenance, Parquet."""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pandas as pd
from dotenv import load_dotenv

from heatshift.paths import REPO_ROOT, processed_dir

log = logging.getLogger("heatshift.ingestion")

USER_AGENT = "heatshift-data-pipeline (+https://github.com/ketki-mude/heatshift)"
RETRY_STATUS = {429, 500, 502, 503, 504}


def configure_logging(level: int = logging.INFO) -> None:
    """Log our own messages; silence the HTTP libraries' request logs.

    httpx logs every request URL at INFO level. The EIA and OpenEI APIs take the API key as a
    URL parameter, so those logs would print secrets.
    """
    logging.basicConfig(level=level, format="%(levelname)s %(message)s")
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


class MissingKeyError(RuntimeError):
    """An API key needed by a download step is not set."""


def require_env(name: str) -> str:
    """Read an API key from the environment or the git-ignored .env file."""
    load_dotenv(REPO_ROOT / ".env", override=False)
    value = os.environ.get(name, "").strip()
    if not value:
        raise MissingKeyError(f"{name} is not set. Add it to .env (see .env.example).")
    return value


def http_client(timeout: float = 120.0) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True, headers={"User-Agent": USER_AGENT})


def redact(params: dict[str, Any] | None) -> dict[str, Any]:
    """Drop secrets before parameters are logged or stored."""
    return {k: v for k, v in (params or {}).items() if "key" not in k.lower()}


def get(
    client: httpx.Client, url: str, params: dict[str, Any] | None = None, attempts: int = 4
) -> httpx.Response:
    """GET with retries on transient failures. Never logs API keys."""
    for attempt in range(1, attempts + 1):
        try:
            response = client.get(url, params=params)
        except httpx.TransportError as exc:
            if attempt == attempts:
                raise
            log.warning("GET %s failed (%s), retry %d", url, type(exc).__name__, attempt)
        else:
            if response.status_code not in RETRY_STATUS or attempt == attempts:
                if response.is_error:
                    # Raise without the request URL, which may contain an API key.
                    raise httpx.HTTPStatusError(
                        f"HTTP {response.status_code} from {url} params={redact(params)}",
                        request=response.request,
                        response=response,
                    )
                return response
            log.warning("GET %s -> HTTP %d, retry %d", url, response.status_code, attempt)
        time.sleep(2**attempt)
    raise AssertionError("unreachable")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download(
    client: httpx.Client, url: str, dest: Path, sha256: str | None = None, force: bool = False
) -> Path:
    """Download url to dest (skipped if dest exists, unless force). Verifies sha256 if given."""
    if dest.exists() and not force:
        log.info("cached %s", dest)
    else:
        log.info("downloading %s", url)
        tmp = dest.with_suffix(dest.suffix + ".part")
        with client.stream("GET", url) as response:
            response.raise_for_status()
            with tmp.open("wb") as f:
                for chunk in response.iter_bytes():
                    f.write(chunk)
        tmp.replace(dest)
    if sha256 is not None:
        actual = sha256_file(dest)
        if actual != sha256:
            raise ValueError(f"{dest.name}: sha256 {actual} does not match pinned {sha256}")
    return dest


@dataclass
class SourceRecord:
    """One row of the `sources` table: where a dataset came from and how far to trust it."""

    dataset: str  # table it feeds, e.g. "weather"
    source: str  # short id used in the tables' `source` column
    title: str
    url: str
    licence: str
    citation: str
    is_synthetic: bool = False
    retrieved_at: str = field(default_factory=lambda: dt.datetime.now(dt.UTC).isoformat())
    sha256: str | None = None
    note: str = ""


@dataclass
class Context:
    """State shared by the ingestion steps of one run."""

    client: httpx.Client
    force: bool = False
    sources: list[SourceRecord] = field(default_factory=list)

    def add_source(self, record: SourceRecord) -> None:
        self.sources = [s for s in self.sources if s.source != record.source]
        self.sources.append(record)


def write_parquet(df: pd.DataFrame, name: str) -> Path:
    path = processed_dir() / f"{name}.parquet"
    df.to_parquet(path, index=False)
    log.info("wrote %s (%d rows)", path, len(df))
    return path


def sources_frame(records: list[SourceRecord]) -> pd.DataFrame:
    return pd.DataFrame([asdict(r) for r in records])


def local_hours(start: dt.date, end: dt.date, tz: str) -> pd.DataFrame:
    """Every local hour from start 00:00 to end 23:00 (inclusive) as ts_local and ts_utc.

    Both columns are naive datetimes: ts_local is site wall-clock time, ts_utc is UTC.
    """
    idx = pd.date_range(
        pd.Timestamp(start), pd.Timestamp(end) + pd.Timedelta(hours=23), freq="h", tz=tz
    )
    return pd.DataFrame(
        {
            "ts_utc": idx.tz_convert("UTC").tz_localize(None),
            "ts_local": idx.tz_localize(None),
        }
    )
