"""Unit tests for the synthetic data generator."""

from __future__ import annotations

import math

from plant_water_mgmt.schema import MISSING_ADC
from plant_water_mgmt.simulator import SimulatorConfig, generate_readings


def test_generates_requested_number_of_samples() -> None:
    readings = generate_readings(SimulatorConfig(steps=120, seed=1, missing_rate=0.0))
    assert len(readings) == 120


def test_contains_exactly_one_irrigation_event() -> None:
    readings = generate_readings(SimulatorConfig(steps=150, seed=1))
    events = [r for r in readings if r.irrigation_event]
    assert len(events) == 1
    assert events[0].water_ml > 0.0


def test_adc_values_stay_in_hardware_range() -> None:
    readings = generate_readings(SimulatorConfig(steps=200, seed=3))
    assert all(0 <= r.soil_adc <= 4095 for r in readings)


def test_same_seed_is_reproducible() -> None:
    a = generate_readings(SimulatorConfig(steps=80, seed=42))
    b = generate_readings(SimulatorConfig(steps=80, seed=42))
    assert [r.soil_adc for r in a] == [r.soil_adc for r in b]
    assert [r.to_row() for r in a] == [r.to_row() for r in b]


def test_different_seed_changes_output() -> None:
    a = generate_readings(SimulatorConfig(steps=80, seed=42))
    b = generate_readings(SimulatorConfig(steps=80, seed=7))
    assert [r.soil_adc for r in a] != [r.soil_adc for r in b]


def test_missing_rate_drops_samples_but_keeps_order() -> None:
    readings = generate_readings(
        SimulatorConfig(steps=100, seed=5, missing_rate=0.3)
    )
    assert len(readings) < 100
    timestamps = [r.timestamp for r in readings]
    assert timestamps == sorted(timestamps)


def test_missing_value_rate_injects_nan_soil_readings() -> None:
    readings = generate_readings(
        SimulatorConfig(steps=120, seed=9, missing_value_rate=0.3)
    )
    nan_rows = [r for r in readings if not math.isfinite(r.soil_voltage)]
    assert nan_rows  # some present rows carry a NaN soil reading
    assert all(r.soil_adc == MISSING_ADC for r in nan_rows)
    # The row count is unchanged (values blanked, not dropped) ...
    assert len(readings) == 120
    # ... and the irrigation event row is never blanked.
    assert all(math.isfinite(r.soil_voltage) for r in readings if r.irrigation_event)


def test_missing_value_rate_zero_keeps_reproducibility() -> None:
    # The NaN mask must not consume RNG state when disabled.
    a = generate_readings(SimulatorConfig(steps=80, seed=42))
    b = generate_readings(SimulatorConfig(steps=80, seed=42, missing_value_rate=0.0))
    assert [r.to_row() for r in a] == [r.to_row() for r in b]


def test_water_volume_changes_post_irrigation_response() -> None:
    low = generate_readings(
        SimulatorConfig(
            steps=100,
            seed=11,
            water_ml=50.0,
            noise_std=0.0,
            transient_spike=0.0,
            missing_rate=0.0,
        )
    )
    high = generate_readings(
        SimulatorConfig(
            steps=100,
            seed=11,
            water_ml=350.0,
            noise_std=0.0,
            transient_spike=0.0,
            missing_rate=0.0,
        )
    )
    low_min_voltage = min(r.soil_voltage for r in low if r.timestamp >= low[80].timestamp)
    high_min_voltage = min(r.soil_voltage for r in high if r.timestamp >= high[80].timestamp)
    assert high_min_voltage < low_min_voltage
