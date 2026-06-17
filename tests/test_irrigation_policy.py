"""Unit tests for the rule-based irrigation policy."""

from __future__ import annotations

from plant_water_mgmt.irrigation_policy import IrrigationPolicy, PolicyConfig
from plant_water_mgmt.schema import WateringDecision


def test_dry_and_confident_recommends_irrigation(make_reading) -> None:
    policy = IrrigationPolicy()
    advice = policy.decide(
        estimated_moisture=0.10, confidence=0.9, reading=make_reading()
    )
    assert advice.decision is WateringDecision.IRRIGATE
    assert advice.watering_score > 0.0


def test_wet_and_confident_holds(make_reading) -> None:
    policy = IrrigationPolicy()
    advice = policy.decide(
        estimated_moisture=0.80, confidence=0.9, reading=make_reading()
    )
    assert advice.decision is WateringDecision.HOLD
    assert advice.watering_score == 0.0


def test_low_confidence_defers_to_monitor(make_reading) -> None:
    policy = IrrigationPolicy(PolicyConfig(min_confidence=0.4))
    advice = policy.decide(
        estimated_moisture=0.10, confidence=0.2, reading=make_reading()
    )
    assert advice.decision is WateringDecision.MONITOR


def test_environmental_demand_increases_score(make_reading) -> None:
    policy = IrrigationPolicy()
    mild = policy.decide(
        estimated_moisture=0.20, confidence=0.9,
        reading=make_reading(lux=0.0, air_temp_c=20.0),
    )
    harsh = policy.decide(
        estimated_moisture=0.20, confidence=0.9,
        reading=make_reading(lux=30_000.0, air_temp_c=35.0),
    )
    assert harsh.watering_score > mild.watering_score
    assert 0.0 <= harsh.watering_score <= 1.0
