"""Guard rails for the honesty and secrets rules: keys and data never enter git."""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
REQUIRED_KEYS = ["OPENEI_API_KEY", "EIA_API_KEY"]


def _git_ignores(path: str) -> bool:
    result = subprocess.run(
        ["git", "check-ignore", "--quiet", "--no-index", path], cwd=ROOT, check=False
    )
    return result.returncode == 0


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.parametrize(
    "path",
    [
        ".env",
        ".env.local",
        "data/raw/burstgpt.csv",
        "data/processed/requests.parquet",
        "heatshift.duckdb",
    ],
)
def test_secrets_and_data_are_git_ignored(path):
    assert _git_ignores(path), f"{path} must be git-ignored"


@pytest.mark.skipif(shutil.which("git") is None, reason="git not installed")
@pytest.mark.parametrize("path", [".env.example", "data/README.md", "data/raw/.gitkeep"])
def test_templates_are_not_git_ignored(path):
    assert not _git_ignores(path), f"{path} must stay tracked"


def test_env_example_lists_keys_without_values():
    lines = (ROOT / ".env.example").read_text().splitlines()
    assignments = dict(
        line.split("=", 1) for line in lines if line.strip() and not line.lstrip().startswith("#")
    )
    for key in REQUIRED_KEYS:
        assert key in assignments, f"{key} missing from .env.example"
        assert assignments[key].strip() == "", f"{key} must be empty in .env.example"
