"""Plots: provenance labels are always present, and the notebook's code runs."""

import json
from pathlib import Path

import matplotlib
import pandas as pd
import pytest

matplotlib.use("Agg")

from heatshift.profiler import plots

ROOT = Path(__file__).resolve().parents[1]
NOTEBOOK = ROOT / "notebooks" / "profile_plots.ipynb"


def texts(fig) -> list[str]:
    return [t.get_text() for ax in fig.axes for t in ax.texts]


def measured_like(df: pd.DataFrame) -> pd.DataFrame:
    """A stand-in for a measured profile: placeholder numbers relabelled (test only)."""
    one = df[df["is_default"]].copy()
    return one.assign(
        profile_id="measured_test",
        is_default=False,
        power_exponent=float("nan"),
        source="heatshift_profiler:test",
        is_synthetic=False,
    )


def test_placeholder_profiles_come_from_config():
    df = plots.placeholder_profiles()
    assert df["is_synthetic"].all()
    assert df["source"].str.startswith("PLACEHOLDER").all()
    assert sorted(df["power_exponent"].unique()) == [0.2, 0.3, 0.4]
    assert df.loc[df["is_default"], "power_exponent"].unique().tolist() == [0.4]


def test_placeholder_figures_are_labelled_on_every_panel():
    df = plots.placeholder_profiles()
    for fig in (plots.plot_profile(df), plots.plot_relative_throughput(df)):
        assert fig._suptitle.get_text().startswith(plots.PLACEHOLDER_LABEL)
        for ax in fig.axes:
            assert any("NOT MEASURED" in t.get_text() for t in ax.texts)
        footer = " ".join(t.get_text() for t in fig.texts)
        assert "PLACEHOLDER: throughput ~ power^0.4" in footer


def test_plot_profile_picks_the_default_or_a_named_profile():
    df = plots.placeholder_profiles()
    assert "placeholder_p0.4" in plots.plot_profile(df)._suptitle.get_text()
    assert "placeholder_p0.2" in plots.plot_profile(df, "placeholder_p0.2")._suptitle.get_text()
    with pytest.raises(ValueError, match="not in"):
        plots.plot_profile(df, "nope")


def test_measured_figures_are_not_watermarked_and_mixed_ones_say_both():
    placeholder = plots.placeholder_profiles()
    measured = measured_like(placeholder)
    fig = plots.plot_profile(measured)
    assert fig._suptitle.get_text().startswith("Measured\n")
    assert not any("NOT MEASURED" in t for t in texts(fig))
    both = plots.plot_relative_throughput(pd.concat([measured, placeholder]))
    assert both._suptitle.get_text().startswith(f"Measured and {plots.PLACEHOLDER_LABEL}")
    labels = [t.get_text() for t in both.axes[0].get_legend().get_texts()]
    assert labels[0] == "measured, test"
    assert all("(not measured)" in label for label in labels[1:])


def test_relative_throughput_is_one_at_the_highest_cap():
    df = plots.placeholder_profiles()
    fig = plots.plot_relative_throughput(df, batch_size=8)
    for line in fig.axes[0].get_lines():
        x, y = line.get_data()
        assert y[x.argmax()] == pytest.approx(1.0)
    with pytest.raises(ValueError, match="not in every profile"):
        plots.plot_relative_throughput(df, batch_size=3)


def test_save_all_writes_pngs(tmp_path):
    paths = plots.save_all(None, tmp_path)
    assert [p.name for p in paths] == [
        "placeholder_profile.png",
        "placeholder_relative_throughput.png",
    ]
    assert all(p.stat().st_size > 10_000 for p in paths)


def test_notebook_has_no_outputs_and_its_code_runs():
    nb = json.loads(NOTEBOOK.read_text())
    cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert cells
    assert all(not c["outputs"] and c["execution_count"] is None for c in cells)
    namespace: dict = {}
    for cell in cells:
        lines = [line for line in cell["source"] if not line.startswith("%")]  # IPython magics
        exec(compile("".join(lines), str(NOTEBOOK), "exec"), namespace)
    assert namespace["RUN_DIR"] is None
    assert namespace["profiles"]["is_synthetic"].all()
