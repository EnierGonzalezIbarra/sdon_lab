"""Unit tests: dimensional conversions and the rejection matrix (CONTRACTS §3).

Golden expectations are the brief's literals — derived from plan §5/§8, never
from the implementation's own output.
"""

from __future__ import annotations

import math

import pytest

from optical_engineering.errors import UnitError
from optical_engineering.units import (
    SPEED_OF_LIGHT_M_PER_S,
    bps_to_gbps,
    check_number,
    db_to_linear,
    dbm_to_mw,
    frequency_hz_to_wavelength_nm,
    gbps_to_bps,
    hz_to_thz,
    km_to_m,
    linear_to_db,
    m_to_km,
    mbps_to_bps,
    mw_to_dbm,
    validate_unit,
    wavelength_nm_to_frequency_hz,
)


# --- speed of light is exact (frozen) ------------------------------------------


def test_speed_of_light_is_exact():
    assert SPEED_OF_LIGHT_M_PER_S == 299792458.0


# --- wavelength <-> frequency round-trips (c exact) -----------------------------


def test_wavelength_frequency_round_trip():
    frequency = wavelength_nm_to_frequency_hz(1550.0)
    assert frequency == pytest.approx(SPEED_OF_LIGHT_M_PER_S / 1550.0e-9, rel=1e-15)
    assert frequency_hz_to_wavelength_nm(frequency) == pytest.approx(1550.0, rel=1e-12)


def test_wavelength_frequency_1300_nm():
    frequency = wavelength_nm_to_frequency_hz(1300.0)
    assert frequency_hz_to_wavelength_nm(frequency) == pytest.approx(1300.0, rel=1e-12)


# --- bit-rate conversions --------------------------------------------------------


def test_gbps_to_bps():
    assert gbps_to_bps(0.155) == 155e6  # 155 Mbps era anchor
    assert gbps_to_bps(10.0) == 10e9


def test_mbps_to_bps():
    assert mbps_to_bps(622.0) == 622e6  # T2.3 P2/P3 anchor


def test_bps_round_trip():
    for bps in (155e6, 622e6, 2.5e9, 10e9):
        assert gbps_to_bps(bps_to_gbps(bps)) == pytest.approx(bps, rel=1e-12)


# --- length conversions -----------------------------------------------------------


def test_km_m_round_trip():
    for km in (0.0, 6.0, 50.0, 700.0):
        assert m_to_km(km_to_m(km)) == pytest.approx(km, rel=1e-12)
    assert km_to_m(2.0) == 2000.0


# --- dB / dBm conversions ----------------------------------------------------------


def test_db_linear_round_trip():
    assert db_to_linear(10.0) == pytest.approx(10.0, rel=1e-12)  # 10 dB = 10.0
    for db in (0.0, 3.0, 20.0):
        assert linear_to_db(db_to_linear(db)) == pytest.approx(db, rel=1e-12)


def test_dbm_mw_anchors():
    assert dbm_to_mw(0.0) == pytest.approx(1.0, rel=1e-12)  # 0 dBm = 1 mW
    assert mw_to_dbm(1.0) == pytest.approx(0.0, rel=1e-12)
    assert dbm_to_mw(-30.0) == pytest.approx(1e-3, rel=1e-9)  # -30 dBm = 1 µW
    for dbm in (-30.0, -3.0, 0.0, 10.0):
        assert mw_to_dbm(dbm_to_mw(dbm)) == pytest.approx(dbm, rel=1e-12)


def test_hz_to_thz():
    assert hz_to_thz(1.0e12) == pytest.approx(1.0, rel=1e-12)


# --- rejection matrix: every case asserts UnitError + rule prefix ----------------


@pytest.mark.parametrize(
    ("call", "prefix"),
    [
        (lambda: check_number(float("nan"), "x"), "nan_value"),
        (lambda: check_number(float("inf"), "x"), "infinity_value"),
        (lambda: check_number(float("-inf"), "x"), "infinity_value"),
        (lambda: check_number(True, "x"), "bool_as_number"),  # bool BEFORE int/float
        (lambda: check_number(False, "x"), "bool_as_number"),
        (lambda: check_number("12", "x"), "invalid_type"),
        (lambda: check_number(None, "x"), "invalid_type"),
        (lambda: km_to_m(-1.0), "negative_length"),
        (lambda: m_to_km(-0.5), "negative_length"),
        (lambda: mw_to_dbm(0.0), "non_physical_value"),  # 0 mW is not a power
        (lambda: mw_to_dbm(-2.0), "non_physical_value"),
        (lambda: dbm_to_mw(float("nan")), "nan_value"),
        (lambda: linear_to_db(0.0), "non_physical_value"),
        (lambda: wavelength_nm_to_frequency_hz(0.0), "non_physical_value"),
        (lambda: wavelength_nm_to_frequency_hz(-1300.0), "non_physical_value"),
        (lambda: gbps_to_bps(-1.0), "non_physical_value"),
    ],
)
def test_rejection_matrix(call, prefix):
    with pytest.raises(UnitError) as excinfo:
        call()
    assert str(excinfo.value).startswith(prefix), str(excinfo.value)


def test_bool_rejected_before_int_check():
    # bool is an int subclass in Python; the house rule must catch it first.
    with pytest.raises(UnitError) as excinfo:
        check_number(True, "length_km", minimum=0.0)
    assert str(excinfo.value).startswith("bool_as_number")


def test_validate_unit():
    assert validate_unit("ps/sqrt-km", ("ps/sqrt-km", "dB/km")) == "ps/sqrt-km"
    with pytest.raises(UnitError) as excinfo:
        validate_unit("ps/km", ("ps/sqrt-km",))
    assert str(excinfo.value).startswith("unknown_unit")
    with pytest.raises(UnitError) as excinfo:
        validate_unit(42, ("ps/sqrt-km",))
    assert str(excinfo.value).startswith("invalid_type")


def test_db_and_dbm_stay_distinct():
    # No function may treat a dB ratio and a dBm power as the same quantity:
    # dbm_to_mw accepts dBm, db_to_linear accepts dB — and mw_to_dbm returns dBm.
    assert dbm_to_mw(0.0) == 1.0
    assert db_to_linear(0.0) == 1.0  # ratio 1, NOT 1 mW
    assert mw_to_dbm(dbm_to_mw(-25.8)) == pytest.approx(-25.8, rel=1e-12)
