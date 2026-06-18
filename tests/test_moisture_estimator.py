"""Unit tests for the confidence-weighted moisture estimator."""

from __future__ import annotations

import math

import pytest

from plant_water_mgmt.moisture_estimator import EstimatorConfig, MoistureEstimator


def test_first_update_seeds_with_observation() -> None:
    est = MoistureEstimator(EstimatorConfig(alpha=0.5))
    assert est.estimate is None
    assert est.update(0.3, confidence=0.5) == pytest.approx(0.3)


def test_zero_confidence_holds_estimate() -> None:
    est = MoistureEstimator(EstimatorConfig(alpha=1.0))
    est.update(0.5, confidence=1.0)  # seed → 0.5
    assert est.update(0.9, confidence=0.0) == pytest.approx(0.5)


def test_full_confidence_and_alpha_moves_to_observation() -> None:
    est = MoistureEstimator(EstimatorConfig(alpha=1.0))
    est.update(0.5, confidence=1.0)  # seed → 0.5
    assert est.update(0.8, confidence=1.0) == pytest.approx(0.8)


def test_converges_toward_constant_observation() -> None:
    est = MoistureEstimator(EstimatorConfig(alpha=0.5, initial_estimate=0.0))
    for _ in range(40):
        est.update(0.7, confidence=1.0)
    assert est.estimate == pytest.approx(0.7, abs=1e-3)


def test_confidence_is_clamped() -> None:
    est = MoistureEstimator(EstimatorConfig(alpha=1.0, initial_estimate=0.0))
    # confidence > 1 should behave like 1.0, not overshoot.
    assert est.update(0.6, confidence=5.0) == pytest.approx(0.6)


def test_missing_observation_does_not_make_estimate_nan() -> None:
    est = MoistureEstimator(EstimatorConfig(missing_initial_estimate=0.45))
    value = est.update(float("nan"), confidence=1.0)
    assert value == pytest.approx(0.45)
    assert not math.isnan(value)
    assert est.update(0.8, confidence=1.0) > value
    held = est.update(float("nan"), confidence=1.0)
    assert held == pytest.approx(est.estimate)
    assert not math.isnan(held)


def test_configured_confidence_clip_limits_update_weight() -> None:
    est = MoistureEstimator(
        EstimatorConfig(alpha=1.0, initial_estimate=0.0, confidence_clip=(0.0, 0.5))
    )
    assert est.update(1.0, confidence=1.0) == pytest.approx(0.5)
