"""Load the TOML config files in config/ (see config/README.md)."""

from __future__ import annotations

import datetime as dt
import tomllib
from dataclasses import dataclass
from typing import Any

from heatshift.paths import config_dir


def load(name: str) -> dict[str, Any]:
    """Load config/<name>.toml as a dict."""
    path = config_dir() / f"{name}.toml"
    with path.open("rb") as f:
        return tomllib.load(f)


@dataclass(frozen=True)
class Window:
    """Calendar range (site-local dates, inclusive) covered by weather, prices and carbon."""

    start: dt.date
    end: dt.date
    analysis_start: dt.date
    analysis_days: int
    lookahead_hours: int

    @property
    def analysis_end(self) -> dt.date:
        """Last local date of the analysis week (inclusive)."""
        return self.analysis_start + dt.timedelta(days=self.analysis_days - 1)


def load_window(cfg: dict[str, Any] | None = None) -> Window:
    cfg = cfg if cfg is not None else load("data")
    w, a = cfg["window"], cfg["analysis_week"]
    window = Window(
        start=w["start"],
        end=w["end"],
        analysis_start=a["start"],
        analysis_days=a["days"],
        lookahead_hours=a["lookahead_hours"],
    )
    lookahead_end = window.analysis_end + dt.timedelta(hours=window.lookahead_hours)
    if not (window.start <= window.analysis_start and lookahead_end <= window.end):
        raise ValueError("config/data.toml: [window] must contain the analysis week plus lookahead")
    return window


def load_sites(cfg: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    """Sites from config/sites.toml, each with at least the keys checked below."""
    cfg = cfg if cfg is not None else load("sites")
    required = {"site_id", "name", "latitude", "longitude", "timezone", "climate"}
    sites = cfg["sites"]
    for site in sites:
        missing = required - site.keys()
        if missing:
            raise ValueError(f"config/sites.toml: site {site.get('site_id')} missing {missing}")
    ids = [s["site_id"] for s in sites]
    if len(ids) != len(set(ids)):
        raise ValueError("config/sites.toml: duplicate site_id")
    return sites
