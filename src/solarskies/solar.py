"""Sun position and plane-of-array (POA) irradiance, so the performance ratio can use the radiation the
tilted panels actually receive instead of the horizontal radiation (GHI) the weather station measures.

  position()  solar zenith and azimuth (NOAA approximations, good to about 0.5 degree)
  erbs()      split GHI into direct normal (DNI) and diffuse horizontal (DHI) radiation (Erbs et al., 1982)
  poa()       radiation on a panel of given tilt and azimuth: beam + isotropic sky diffuse + ground reflection

Azimuths are degrees clockwise from north (180 = facing south). Hourly rows are evaluated at mid-hour.
"""

from __future__ import annotations

import math
from datetime import datetime

SOLAR_CONSTANT = 1367.0
ALBEDO = 0.2
MAX_ZENITH = 87.0          # below the horizon (or almost): no beam


def cosd(deg: float) -> float:
    return math.cos(math.radians(deg))


def sind(deg: float) -> float:
    return math.sin(math.radians(deg))


def position(t_utc: datetime, lat: float, lon: float) -> tuple[float, float]:
    """(zenith, azimuth) in degrees for a UTC time."""
    doy = t_utc.timetuple().tm_yday
    hour = t_utc.hour + t_utc.minute / 60 + t_utc.second / 3600
    g = 2 * math.pi / 365 * (doy - 1 + (hour - 12) / 24)                 # fractional year, radians
    eot = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                    - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))          # minutes
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    true_solar_min = hour * 60 + eot + 4 * lon
    ha = math.radians(true_solar_min / 4 - 180)                           # hour angle
    phi = math.radians(lat)
    cos_zen = math.sin(phi) * math.sin(decl) + math.cos(phi) * math.cos(decl) * math.cos(ha)
    zen = math.acos(max(-1.0, min(1.0, cos_zen)))
    sin_zen = math.sin(zen)
    if sin_zen < 1e-9:
        return 0.0, 180.0
    cos_az = (math.sin(decl) - math.sin(phi) * cos_zen) / (math.cos(phi) * sin_zen)
    az = math.degrees(math.acos(max(-1.0, min(1.0, cos_az))))
    if ha > 0:                                                            # afternoon: sun in the west
        az = 360 - az
    return math.degrees(zen), az


def erbs(ghi: float, zenith: float, day_of_year: int) -> tuple[float, float]:
    """(DNI, DHI) from GHI. With the sun at MAX_ZENITH or lower in the sky, everything is diffuse."""
    if ghi <= 0:
        return 0.0, 0.0
    if zenith >= MAX_ZENITH:
        return 0.0, ghi
    extra = SOLAR_CONSTANT * (1 + 0.033 * math.cos(2 * math.pi * day_of_year / 365))
    kt = min(ghi / (extra * cosd(zenith)), 1.0)
    if kt <= 0.22:
        frac = 1 - 0.09 * kt
    elif kt <= 0.8:
        frac = 0.9511 - 0.1604 * kt + 4.388 * kt**2 - 16.638 * kt**3 + 12.336 * kt**4
    else:
        frac = 0.165
    dhi = ghi * frac
    return (ghi - dhi) / cosd(zenith), dhi


def poa(ghi: float | None, t_utc: datetime, lat: float, lon: float, tilt: float, azimuth: float,
        albedo: float = ALBEDO) -> float | None:
    """Radiation on the panel plane (W/m2) for one horizontal reading taken at t_utc."""
    if ghi is None:
        return None
    if ghi <= 0:
        return 0.0
    zen, sun_az = position(t_utc, lat, lon)
    dni, dhi = erbs(ghi, zen, t_utc.timetuple().tm_yday)
    cos_aoi = cosd(zen) * cosd(tilt) + sind(zen) * sind(tilt) * cosd(sun_az - azimuth)
    beam = dni * max(cos_aoi, 0.0)
    sky = dhi * (1 + cosd(tilt)) / 2
    ground = ghi * albedo * (1 - cosd(tilt)) / 2
    return beam + sky + ground
