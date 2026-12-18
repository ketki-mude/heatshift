"""The `sites` table: location, climate, grid region, tariff, water price and water stress.

Every value comes from config/sites.toml, where each one carries its citation. Water prices are
converted to USD per cubic metre here, using exact unit definitions.

Water stress: `water_stress_score` (0-5) is the value the model uses. It is the WRI Aqueduct 4.0
sub-basin score unless the site has a documented `water_stress_override` (Singapore, decision
D33). The sub-basin values are always kept in the `aqueduct_*` columns for sensitivity runs.
"""

from __future__ import annotations

import pandas as pd

from heatshift.ingestion.common import Context, SourceRecord

M3_PER_CCF = 2.8316846592  # 1 CCF = 100 cubic feet (exact)
M3_PER_1000_GAL = 3.785411784  # 1,000 US gallons (exact)


def water_price_usd_per_m3(water: dict) -> float:
    """Convert a published water volume charge to USD per m3."""
    price, unit = float(water["price"]), water["unit"]
    fx = float(water.get("fx_local_per_usd", 1.0))
    if unit == "USD_per_ccf":
        return price / M3_PER_CCF
    if unit == "USD_per_1000_gal":
        return price / M3_PER_1000_GAL
    if unit == "USD_per_m3":
        return price
    if unit == "local_per_m3":
        return price / fx
    raise ValueError(f"unknown water price unit {unit!r}")


def water_stress(site: dict) -> tuple[float, str, str]:
    """(score used by the model, its label, its basis: the source id it comes from)."""
    override = site.get("water_stress_override")
    if override:
        return float(override["score"]), override["label"], override["source"]
    aq = site["aqueduct"]
    return float(aq["bws_score"]), aq["bws_label"], "wri_aqueduct_4_0"


def build_sites(ctx: Context, sites: list[dict]) -> pd.DataFrame:
    rows = []
    for s in sites:
        water, aq = s["water"], s["aqueduct"]
        stress_score, stress_label, stress_basis = water_stress(s)
        rows.append(
            {
                "site_id": s["site_id"],
                "name": s["name"],
                "latitude": float(s["latitude"]),
                "longitude": float(s["longitude"]),
                "timezone": s["timezone"],
                "climate": s["climate"],
                "eia_ba": s["carbon"].get("eia_ba"),
                "carbon_resolution": "hourly" if s["carbon"]["kind"] == "eia930" else "annual",
                "tariff_kind": s["tariff"]["kind"],
                "tariff_id": s["tariff"].get("urdb_label") or s["tariff"].get("tariff_id"),
                "water_price_usd_per_m3": water_price_usd_per_m3(water),
                "water_price_source": water["source"],
                "water_stress_score": stress_score,
                "water_stress_label": stress_label,
                "water_stress_basis": stress_basis,
                "aqueduct_string_id": aq["string_id"],
                "aqueduct_bws_raw": float(aq["bws_raw"]),
                "aqueduct_bws_score": float(aq["bws_score"]),
                "aqueduct_bws_label": aq["bws_label"],
                "aqueduct_note": aq.get("note", ""),
                "source": "config/sites.toml",
                "is_synthetic": False,
            }
        )
        ctx.add_source(
            SourceRecord(
                dataset="sites",
                source=water["source"],
                title=water["title"],
                url=water["url"],
                licence=water.get("licence", "public rate schedule"),
                citation=water["citation"],
                note=water.get("note", ""),
            )
        )
        if override := s.get("water_stress_override"):
            ctx.add_source(
                SourceRecord(
                    dataset="sites",
                    source=override["source"],
                    title=override["title"],
                    url=override["url"],
                    licence=override["licence"],
                    citation=override["citation"],
                    note=f"Water stress override for {s['site_id']} ({override['level']} level). "
                    f"{override['note']}",
                )
            )
    ctx.add_source(
        SourceRecord(
            dataset="sites",
            source="config/sites.toml",
            title="Site parameters entered by hand from cited publications",
            url="config/sites.toml",
            licence="Apache-2.0 (this repository); values from the sources listed for 'sites'",
            citation="See the per-value citations in config/sites.toml",
            note="Tariff, carbon, water and water-stress values each carry their own citation.",
        )
    )
    aq_cfg = sites[0]["aqueduct"]
    ctx.add_source(
        SourceRecord(
            dataset="sites",
            source="wri_aqueduct_4_0",
            title="WRI Aqueduct 4.0 baseline annual water stress",
            url=aq_cfg["url"],
            licence=aq_cfg["licence"],
            citation=aq_cfg["citation"],
            note=(
                "Sub-basin values entered by hand; string_id identifies the row in the CSV. "
                "Used as water_stress_score unless a site has a documented override."
            ),
        )
    )
    return pd.DataFrame(rows)
