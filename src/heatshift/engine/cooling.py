"""Hourly cooling model: from outside temperature and humidity to PUE and WUE.

A simplified single-facility model (docs/method.md; parameters in config/cooling.toml). Every
kWh of IT energy becomes 1 kWh of heat that the cooling system removes. All outputs are per
kWh of IT energy in that hour, so cooling energy and water scale linearly with IT energy, which
keeps the planner a linear program.

Facility types:

- "evaporative" (default): air-side economiser, direct evaporative cooling, chiller with a
  cooling tower.
- "dry_cooler": air-side economiser, chiller whose heat goes to an air-cooled dry cooler. It
  uses no water.

Air path, with supply setpoint T_s, server temperature rise dT and return air T_r = T_s + dT:

1. Outside air is usable only if its dew point is at most `max_dew_point_c`.
2. Free cooling: outside air at or below T_s (mixed with return air), so fans only.
3. Evaporative (evaporative facility only): outside air is cooled towards its wet-bulb,
   T_evap = T - e * (T - T_wb), but not below T_s and not so far that the supply air's dew
   point rises above `max_dew_point_c` (evaporation adds moisture).
4. The chiller trims what is left: chiller load = (T_after - T_s) / dT of the IT heat.
5. Otherwise the facility recirculates and the chiller removes all the heat. Which of the two
   air paths runs in an hour (`air_path`):
   - "cost" (default, D50): the cheaper one at that hour's electricity price and weighted water
     price (water price x stress weight). Carbon is left out, so the choice is a property of
     the facility, the same for every policy. Outside air is only possible when its dew point
     is at most `max_dew_point_c`.
   - "fixed_rule" (the Phase 3 rule, kept as a sensitivity run): outside air whenever it is
     dry enough and, after evaporation, cooler than the return air (fewest chiller kWh).
   Within the outside-air path, maximum evaporation is always best: moving a kWh of heat from
   the chiller to evaporation saves electricity and also water (the tower must evaporate the
   chiller's own electricity too).

Water: heat removed by evaporation (outside-air stage, and the cooling tower's rejected heat,
which is the chiller load plus the chiller's own electricity) / latent heat, times the bleed
factor CoC / (CoC - 1). Chiller COP is a fixed fraction of the Carnot COP between the chilled
water and the condenser water (wet-bulb + tower approach, or dry-bulb + dry-cooler approach),
capped at `cop_max`.

Fans move the airflow that carries the IT heat at the server temperature rise:
kW per kW IT = W/cfm x cfm per kW / 1000, with cfm per kW = 1 / (rho x cp x dT). Electrical
distribution losses come from the UPS efficiency: 1 / efficiency - 1 per kWh of IT.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from heatshift.engine.psychro import Magnus, humidity_ratio, wet_bulb_stull_c

FACILITY_TYPES = ("evaporative", "dry_cooler")
AIR_PATHS = ("cost", "fixed_rule")
CFM_PER_M3_PER_S = 2118.88  # 1 m3/s = 2118.88 ft3/min
MODES = ("free", "evaporative", "evaporative+chiller", "economiser+chiller", "chiller")
COOLING_COLUMNS = [
    "dew_point_c",
    "wet_bulb_c",
    "mode",
    "outside_air",
    "evaporative_heat_fraction",
    "chiller_load_fraction",
    "chiller_cop",
    "fan_kwh",
    "chiller_kwh",
    "heat_rejection_kwh",
    "distribution_kwh",
    "cooling_kwh",
    "pue",
    "evaporative_water_l",
    "tower_water_l",
    "wue_l_per_kwh",
]


@dataclass(frozen=True)
class CoolingParams:
    facility: str
    magnus: Magnus
    pressure_hpa: float
    air_cp_kj_per_kg_k: float
    latent_heat_kj_per_kg: float
    air_density_kg_per_m3: float
    supply_c: float
    server_delta_t_k: float
    max_dew_point_c: float
    evaporative_effectiveness: float
    cycles_of_concentration: float
    chilled_water_c: float
    tower_approach_k: float
    dry_cooler_approach_k: float
    carnot_fraction: float
    cop_max: float
    fan_w_per_cfm: float
    tower_kw_per_kw_rejected: float
    dry_cooler_kw_per_kw_rejected: float
    ups_efficiency: float
    air_path: str = "cost"

    def __post_init__(self) -> None:
        if self.facility not in FACILITY_TYPES:
            raise ValueError(f"facility must be one of {FACILITY_TYPES}")
        if self.air_path not in AIR_PATHS:
            raise ValueError(f"air path must be one of {AIR_PATHS}")
        if not 0 < self.evaporative_effectiveness <= 1:
            raise ValueError("evaporative effectiveness must lie in (0, 1]")
        if self.cycles_of_concentration <= 1:
            raise ValueError("cycles of concentration must be > 1")
        if self.server_delta_t_k <= 0 or self.cop_max <= 0 or not 0 < self.carnot_fraction < 1:
            raise ValueError("temperature rise and COP cap must be positive, fraction in (0, 1)")
        if not 0 < self.ups_efficiency <= 1:
            raise ValueError("UPS efficiency must lie in (0, 1]")

    @property
    def water_l_per_kwh(self) -> float:
        """Litres evaporated per kWh of heat (1 kg of water per litre)."""
        return 3600.0 / self.latent_heat_kj_per_kg

    @property
    def bleed_factor(self) -> float:
        """Make-up water per unit evaporated: CoC / (CoC - 1)."""
        c = self.cycles_of_concentration
        return c / (c - 1.0)

    @property
    def fan_kw_per_kw_it(self) -> float:
        """Air-handler fan power per kW of IT heat."""
        m3_per_s = 1.0 / (
            self.air_density_kg_per_m3 * self.air_cp_kj_per_kg_k * self.server_delta_t_k
        )
        return self.fan_w_per_cfm * m3_per_s * CFM_PER_M3_PER_S / 1000.0

    @property
    def distribution_loss_fraction(self) -> float:
        return 1.0 / self.ups_efficiency - 1.0

    @classmethod
    def from_config(
        cls,
        cfg: dict,
        facility: str | None = None,
        air_path: str | None = None,
        max_dew_point_c: float | None = None,
    ) -> CoolingParams:
        p, a, e, c = cfg["psychrometrics"], cfg["air"], cfg["evaporative"], cfg["chiller"]
        x, el = cfg["auxiliary"], cfg["electrical"]
        return cls(
            facility=facility or cfg["facility"]["type"],
            air_path=air_path or cfg["facility"]["air_path"],
            magnus=Magnus(a=p["magnus_a"], b=p["magnus_b_c"], c0=p["magnus_c0_hpa"]),
            pressure_hpa=p["pressure_hpa"],
            air_cp_kj_per_kg_k=p["air_cp_kj_per_kg_k"],
            latent_heat_kj_per_kg=p["latent_heat_kj_per_kg"],
            air_density_kg_per_m3=p["air_density_kg_per_m3"],
            supply_c=a["supply_c"],
            server_delta_t_k=a["server_delta_t_k"],
            max_dew_point_c=a["max_dew_point_c"] if max_dew_point_c is None else max_dew_point_c,
            evaporative_effectiveness=e["effectiveness"],
            cycles_of_concentration=e["cycles_of_concentration"],
            chilled_water_c=c["chilled_water_c"],
            tower_approach_k=c["tower_approach_k"],
            dry_cooler_approach_k=c["dry_cooler_approach_k"],
            carnot_fraction=c["carnot_fraction"],
            cop_max=c["cop_max"],
            fan_w_per_cfm=x["fan_w_per_cfm"],
            tower_kw_per_kw_rejected=x["tower_kw_per_kw_rejected"],
            dry_cooler_kw_per_kw_rejected=x["dry_cooler_kw_per_kw_rejected"],
            ups_efficiency=el["ups_efficiency"],
        )


def carnot_cop(cold_c, hot_c) -> np.ndarray:
    """Carnot cooling COP between a cold and a hot temperature (C); inf when hot <= cold."""
    cold = np.asarray(cold_c, dtype=float)
    lift = np.asarray(hot_c, dtype=float) - cold
    safe = np.where(lift > 0, lift, 1.0)
    return np.where(lift > 0, (cold + 273.15) / safe, np.inf)


def chiller_cop(sink_c, p: CoolingParams) -> np.ndarray:
    """COP = carnot_fraction x Carnot COP(chilled water, condenser water), capped at cop_max.

    Condenser water = sink + approach: wet-bulb + tower approach, or dry-bulb + dry-cooler
    approach. The fraction is calibrated at standard rating conditions (config/cooling.toml).
    """
    approach = p.tower_approach_k if p.facility == "evaporative" else p.dry_cooler_approach_k
    condenser = np.asarray(sink_c, dtype=float) + approach
    return np.minimum(p.carnot_fraction * carnot_cop(p.chilled_water_c, condenser), p.cop_max)


def hourly_cooling(
    temp_c,
    rh_pct,
    p: CoolingParams,
    price_usd_per_kwh=None,
    water_usd_per_l=None,
) -> pd.DataFrame:
    """Cooling per kWh of IT energy for each hour (rows aligned with the inputs).

    `price_usd_per_kwh` (per hour or one value) and `water_usd_per_l` (water price x stress
    weight / 1000) are needed by the "cost" air path; the "fixed_rule" path ignores them.
    """
    t = np.asarray(temp_c, dtype=float)
    rh = np.asarray(rh_pct, dtype=float)
    dp = p.magnus.dew_point_c(t, rh)
    twb = wet_bulb_stull_c(t, rh)
    t_s, dt = p.supply_c, p.server_delta_t_k
    t_r = t_s + dt
    evaporative = p.facility == "evaporative"

    hot = np.maximum(t, t_s)  # outside air that needs cooling down to T_s
    if evaporative:
        reachable = t - p.evaporative_effectiveness * (t - twb)
        w_out = humidity_ratio(p.magnus.vapour_pressure_hpa(t, rh), p.pressure_hpa)
        w_max = humidity_ratio(p.magnus.saturation_hpa(p.max_dew_point_c), p.pressure_hpa)
        # adiabatic evaporation: cp * dT = latent * dW (per kg of dry air)
        humidity_room_k = np.maximum(0.0, (w_max - w_out) * p.latent_heat_kj_per_kg)
        humidity_room_k /= p.air_cp_kj_per_kg_k
        after = np.maximum.reduce([reachable, t - humidity_room_k, np.full_like(t, t_s)])
        after = np.minimum(after, hot)
    else:
        after = hot

    sink = twb if evaporative else t
    cop = chiller_cop(sink, p)

    def path(evap, load):
        """Chiller kWh, heat-rejection kWh and water (L) per kWh IT for one air path."""
        chiller_kwh = load / cop
        rejected = load + chiller_kwh  # heat the tower or dry cooler must reject
        if evaporative:
            tower_water = rejected * p.water_l_per_kwh * p.bleed_factor
            rejection_kwh = rejected * p.tower_kw_per_kw_rejected
        else:
            tower_water = np.zeros_like(t)
            rejection_kwh = rejected * p.dry_cooler_kw_per_kw_rejected
        evap_water = evap * p.water_l_per_kwh * p.bleed_factor
        return chiller_kwh, rejection_kwh, evap_water, tower_water

    evap_oa = (hot - after) / dt
    load_oa = (after - t_s) / dt
    outside = path(evap_oa, load_oa)
    recirc = path(np.zeros_like(t), np.ones_like(t))
    available = dp <= p.max_dew_point_c
    if p.air_path == "fixed_rule":
        use_outside = available & (after < t_r)
    else:
        if price_usd_per_kwh is None or water_usd_per_l is None:
            raise ValueError("the cost air path needs the electricity and water prices")
        price = np.broadcast_to(np.asarray(price_usd_per_kwh, dtype=float), t.shape)
        water = np.broadcast_to(np.asarray(water_usd_per_l, dtype=float), t.shape)

        def cost(x):
            return (x[0] + x[1]) * price + (x[2] + x[3]) * water

        use_outside = available & (cost(outside) <= cost(recirc))

    evap = np.where(use_outside, evap_oa, 0.0)
    load = np.where(use_outside, load_oa, 1.0)
    chiller_kwh, rejection_kwh, evap_water, tower_water = (
        np.where(use_outside, o, r) for o, r in zip(outside, recirc, strict=True)
    )
    fan = np.full_like(t, p.fan_kw_per_kw_it)
    dist = np.full_like(t, p.distribution_loss_fraction)
    cooling = fan + chiller_kwh + rejection_kwh

    mode = np.select(
        [
            ~use_outside,
            (evap > 0) & (load > 0),
            evap > 0,
            load > 0,
        ],
        ["chiller", "evaporative+chiller", "evaporative", "economiser+chiller"],
        default="free",
    )
    return pd.DataFrame(
        {
            "dew_point_c": dp,
            "wet_bulb_c": twb,
            "mode": mode,
            "outside_air": use_outside,
            "evaporative_heat_fraction": evap,
            "chiller_load_fraction": load,
            "chiller_cop": cop,
            "fan_kwh": fan,
            "chiller_kwh": chiller_kwh,
            "heat_rejection_kwh": rejection_kwh,
            "distribution_kwh": dist,
            "cooling_kwh": cooling,
            "pue": 1.0 + cooling + dist,
            "evaporative_water_l": evap_water,
            "tower_water_l": tower_water,
            "wue_l_per_kwh": evap_water + tower_water,
        }
    )[COOLING_COLUMNS]
