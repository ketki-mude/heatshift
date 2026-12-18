"""Phase 0 smoke tests: the package installs, imports, and the solver stack works."""

import importlib
import tomllib
from pathlib import Path

import pytest

import heatshift

ROOT = Path(__file__).resolve().parents[1]
SUBPACKAGES = ["ingestion", "profiler", "engine", "experiments", "forecasting", "api"]


def test_version_matches_pyproject():
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert heatshift.__version__ == pyproject["project"]["version"]


@pytest.mark.parametrize("name", SUBPACKAGES)
def test_subpackage_imports(name):
    module = importlib.import_module(f"heatshift.{name}")
    assert module.__doc__, f"heatshift.{name} should describe its purpose in a docstring"


def test_cvxpy_solves_a_known_lp_with_highs():
    """The planner needs CVXPY + HiGHS. Solve an LP whose optimum is known by hand."""
    import cvxpy as cp

    assert "HIGHS" in cp.installed_solvers()
    # minimise x + 2y  s.t.  x + y >= 3,  x <= 2,  x, y >= 0   ->  x = 2, y = 1, objective 4
    x = cp.Variable(nonneg=True)
    y = cp.Variable(nonneg=True)
    problem = cp.Problem(cp.Minimize(x + 2 * y), [x + y >= 3, x <= 2])
    problem.solve(solver=cp.HIGHS)
    assert problem.status == cp.OPTIMAL
    assert problem.value == pytest.approx(4.0)
    assert x.value == pytest.approx(2.0)
    assert y.value == pytest.approx(1.0)


def test_lightgbm_loads():
    """LightGBM needs OpenMP at import time; fail early if the runtime library is missing."""
    try:
        import lightgbm
    except OSError as exc:  # pragma: no cover - depends on the machine
        pytest.fail(
            "LightGBM could not load its OpenMP runtime. "
            "On macOS install it with `brew install libomp`. Original error: " + str(exc)
        )
    assert lightgbm.__version__
