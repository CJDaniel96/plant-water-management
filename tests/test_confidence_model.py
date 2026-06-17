"""Unit tests for the baseline confidence model."""

from __future__ import annotations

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
