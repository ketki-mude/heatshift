"""The generated sanity table in docs/method.md."""

import pandas as pd
import pytest

from heatshift.engine import sanity
from heatshift.ingestion.database import TABLES
from heatshift.paths import REPO_ROOT, db_path, processed_dir

HAS_DATA = all((processed_dir() / f"{t}.parquet").exists() for t in TABLES) and db_path().exists()


def test_method_doc_has_the_sanity_markers():
    doc = (REPO_ROOT / "docs" / "method.md").read_text()
    assert doc.count(sanity.START) == 1 and doc.count(sanity.END) == 1


def test_write_replaces_only_the_text_between_markers(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text(f"before\n{sanity.START}\nold\n{sanity.END}\nafter\n")
    sanity.write("new table", path)
    assert path.read_text() == f"before\n{sanity.START}\nnew table\n{sanity.END}\nafter\n"
    path.write_text("no markers")
    with pytest.raises(ValueError, match="markers"):
        sanity.write("x", path)


def test_markdown_says_the_figures_are_simulated():
    table = pd.DataFrame(
        [
            {
                "site": "A",
                "facility": "evaporative",
                "pue_week": 1.2,
                "wue_week": 1.0,
                "pue_window": 1.1,
                "wue_window": 0.5,
                "chiller_only_hours_week_pct": 10.0,
                "window": "1 Jan - 2 Jan 2024",
            }
        ]
    )
    text = sanity.markdown(table)
    assert "Simulated" in text and "| A | evaporative | 1.200 |" in text


@pytest.mark.data
@pytest.mark.skipif(not HAS_DATA, reason="processed data not found: run `make data`")
def test_model_table_covers_every_site_and_facility():
    t = sanity.model_table()
    assert len(t) == 3 * 2
    assert (t.loc[t.facility == "dry_cooler", ["wue_week", "wue_window"]] == 0).all().all()
    assert (t[["pue_week", "pue_window"]] > 1).all().all()
