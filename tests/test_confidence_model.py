"""Unit tests for the baseline confidence model."""

from __future__ import annotations

from datetime import timedelta

import pytest

from plant_water_mgmt.confidence_model import BaselineConfidenceModel, ConfidenceConfig
from plant_water_mgmt.schema import RecoveryPhase


def test_stable_in_range_observation_is_fully_trusted(make_reading) -> None:
    model = BaselineConfidenceModel()
    factors = model.score(
        reading=make_reading(), normalized=0.5, phase=RecoveryPhase.STABLE
    )
    assert factors.score == pytest.approx(1.0)
    assert 0.0 <= factors.score <= 1.0


def test_large_jump_reduces_confidence(make_reading) -> None:
    model = BaselineConfidenceModel(ConfidenceConfig(max_plausible_step=0.15))
    # Establish a stable history around 0.5 ...
    for _ in range(3):
        model.score(reading=make_reading(), normalized=0.5, phase=RecoveryPhase.STABLE)
    # ... then a sudden jump should be distrusted.
    jumped = model.score(
        reading=make_reading(), normalized=0.95, phase=RecoveryPhase.STABLE
    )
    assert jumped.score < 0.5


def test_transient_phase_caps_confidence(make_reading) -> None:
    cfg = ConfidenceConfig(transient_confidence=0.2)
    model = BaselineConfidenceModel(cfg)
    factors = model.score(
        reading=make_reading(), normalized=0.5, phase=RecoveryPhase.TRANSIENT
    )
    assert factors.score == pytest.approx(0.2)


def test_out_of_range_value_is_distrusted(make_reading) -> None:
    model = BaselineConfidenceModel(ConfidenceConfig(range_margin=0.2))
    factors = model.score(
        reading=make_reading(), normalized=1.5, phase=RecoveryPhase.STABLE
    )
    assert factors.score == pytest.approx(0.0)


def test_bad_environment_lowers_confidence(make_reading) -> None:
    model = BaselineConfidenceModel(ConfidenceConfig(environment_penalty=0.5))
    factors = model.score(
        reading=make_reading(air_temp_c=999.0),  # implausible temperature
        normalized=0.5,
        phase=RecoveryPhase.STABLE,
    )
    assert factors.score == pytest.approx(0.5)


def test_every_confidence_factor_is_clamped_to_unit_range(make_reading) -> None:
    model = BaselineConfidenceModel()
    factors = model.score(
        reading=make_reading(air_temp_c=999.0, air_rh=-1.0, lux=-10.0),
        normalized=1.5,
        phase=RecoveryPhase.DEGRADED,
    )
    values = (
        factors.range_factor,
        factors.stability_factor,
        factors.recovery_factor,
        factors.environment_factor,
        factors.missing_data_factor,
        factors.score,
    )
    assert all(0.0 <= value <= 1.0 for value in values)


def test_missing_observation_zeroes_missing_data_confidence(make_reading) -> None:
    model = BaselineConfidenceModel()
    factors = model.score(
        reading=make_reading(soil_voltage=float("nan"), soil_adc=0),
        normalized=float("nan"),
        phase=RecoveryPhase.STABLE,
    )
    assert factors.missing_data_factor == pytest.approx(0.0)
    assert factors.score == pytest.approx(0.0)


def test_timestamp_gap_lowers_missing_data_confidence(make_reading) -> None:
    cfg = ConfidenceConfig(expected_interval_s=60.0, max_interval_multiplier=1.5)
    model = BaselineConfidenceModel(cfg)
    first = make_reading()
    model.score(reading=first, normalized=0.5, phase=RecoveryPhase.STABLE)
    late = make_reading(timestamp=first.timestamp + timedelta(minutes=8))
    factors = model.score(reading=late, normalized=0.5, phase=RecoveryPhase.STABLE)
    assert factors.missing_data_factor < 1.0
