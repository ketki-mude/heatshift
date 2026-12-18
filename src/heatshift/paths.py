"""Filesystem locations.

Environment overrides (used by tests and containers):
    HEATSHIFT_DATA_DIR    folder with raw/, processed/ and heatshift.duckdb (default: <repo>/data)
    HEATSHIFT_CONFIG_DIR  folder holding the TOML config files (default: <repo>/config)
    HEATSHIFT_RESULTS_DIR folder with the committed results (default: <repo>/results)
"""

from __future__ import annotations

import os
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def config_dir() -> Path:
    return Path(os.environ.get("HEATSHIFT_CONFIG_DIR", REPO_ROOT / "config"))


def results_dir() -> Path:
    return Path(os.environ.get("HEATSHIFT_RESULTS_DIR", REPO_ROOT / "results"))


def data_dir() -> Path:
    return Path(os.environ.get("HEATSHIFT_DATA_DIR", REPO_ROOT / "data"))


def raw_dir(source: str) -> Path:
    """Folder for one source's downloaded files, e.g. data/raw/burstgpt."""
    path = data_dir() / "raw" / source
    path.mkdir(parents=True, exist_ok=True)
    return path


def processed_dir() -> Path:
    path = data_dir() / "processed"
    path.mkdir(parents=True, exist_ok=True)
    return path


def db_path() -> Path:
    return data_dir() / "heatshift.duckdb"
