"""P5.4: sun position and plane-of-array (POA) irradiance. Pure."""

from datetime import UTC, datetime

import pytest

from solarskies import solar

SFAX = (34.74, 10.76)


def test_noon_zenith_at_equinox_is_the_latitude():
    # solar noon in Sfax is about 11:15 UTC (longitude 10.76 E, equation of time ~ -7 min on 20 March)
    zen, az = solar.position(datetime(2026, 3, 20, 11, 15, tzinfo=UTC), *SFAX)
    assert zen == pytest.approx(34.7, abs=1.0)
    assert az == pytest.approx(180, abs=5)                    # due south


def test_night_and_flat_panel():
    assert solar.poa(0.0, datetime(2026, 6, 1, 0, tzinfo=UTC), *SFAX, tilt=30, azimuth=180) == 0.0
    t = datetime(2026, 6, 1, 9, 30, tzinfo=UTC)
    assert solar.poa(700.0, t, *SFAX, tilt=0, azimuth=180) == pytest.approx(700.0, rel=1e-6)   # flat = GHI


def test_tilted_panel_gains_in_winter_loses_little_in_summer():
    winter = datetime(2026, 1, 15, 11, 15, tzinfo=UTC)
    summer = datetime(2026, 6, 21, 11, 15, tzinfo=UTC)
    assert solar.poa(550.0, winter, *SFAX, tilt=30, azimuth=180) > 550 * 1.25   # low sun: big gain
    assert solar.poa(950.0, summer, *SFAX, tilt=30, azimuth=180) < 950 * 1.02   # high sun: about level


def test_erbs_split_conserves_ghi():
    zen = 40.0
    dni, dhi = solar.erbs(600.0, zen, day_of_year=100)
    assert dni * solar.cosd(zen) + dhi == pytest.approx(600.0, rel=1e-9)
    assert 0 < dhi < 600
