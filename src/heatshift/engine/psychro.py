"""Moist-air formulas: saturation vapour pressure, dew point, wet-bulb, humidity ratio.

- Saturation vapour pressure and dew point: Magnus form over water (coefficients in
  config/cooling.toml, [psychrometrics]).
- Wet-bulb: Stull (2011), an empirical fit at standard sea-level pressure, valid for
  relative humidity 5-99 % and air temperature -20 to 50 C. Inputs outside that range raise.
- Humidity ratio: kg water vapour per kg dry air, from the vapour pressure.

Everything works on NumPy arrays (or floats). Temperatures in C, relative humidity in %.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

STULL_RH_RANGE = (5.0, 99.0)
STULL_T_RANGE = (-20.0, 50.0)
RATIO_VAPOUR_DRY_AIR = 0.621945  # molar mass of water / dry air (ASHRAE Fundamentals)


@dataclass(frozen=True)
class Magnus:
    """e_s(T) = c0 * exp(a * T / (b + T)), in hPa with T in C."""

    a: float
    b: float
    c0: float

    def saturation_hpa(self, t_c):
        t = np.asarray(t_c, dtype=float)
        return self.c0 * np.exp(self.a * t / (self.b + t))

    def dew_point_c(self, t_c, rh_pct):
        t = np.asarray(t_c, dtype=float)
        rh = np.asarray(rh_pct, dtype=float)
        if np.any(rh <= 0) or np.any(rh > 100):
            raise ValueError("relative humidity must lie in (0, 100] %")
        gamma = np.log(rh / 100.0) + self.a * t / (self.b + t)
        return self.b * gamma / (self.a - gamma)

    def vapour_pressure_hpa(self, t_c, rh_pct):
        return np.asarray(rh_pct, dtype=float) / 100.0 * self.saturation_hpa(t_c)


def wet_bulb_stull_c(t_c, rh_pct):
    """Stull (2011) wet-bulb temperature (C). Raises outside the fit's stated validity range."""
    t = np.asarray(t_c, dtype=float)
    rh = np.asarray(rh_pct, dtype=float)
    lo, hi = STULL_RH_RANGE
    if np.any(rh < lo) or np.any(rh > hi):
        raise ValueError(f"Stull (2011) is valid for RH {lo}-{hi} %")
    lo, hi = STULL_T_RANGE
    if np.any(t < lo) or np.any(t > hi):
        raise ValueError(f"Stull (2011) is valid for T {lo} to {hi} C")
    return (
        t * np.arctan(0.151977 * np.sqrt(rh + 8.313659))
        + np.arctan(t + rh)
        - np.arctan(rh - 1.676331)
        + 0.00391838 * rh**1.5 * np.arctan(0.023101 * rh)
        - 4.686035
    )


def humidity_ratio(vapour_hpa, pressure_hpa: float):
    """kg of water vapour per kg of dry air."""
    e = np.asarray(vapour_hpa, dtype=float)
    return RATIO_VAPOUR_DRY_AIR * e / (pressure_hpa - e)
