"""Shared pytest fixtures. No fixture here touches real hardware."""

from __future__ import annotations

from datetime import datetime
from typing import Callable

import pytest

from plant_water_mgmt.schema import SensorReading
from plant_water_mgmt.simulator import SimulatorConfig, generate_readings


@pytest.fixture
def make_reading() -> Callable[..., SensorReading]:
    """Factory producing a sane :class:`SensorReading`, overridable per field."""

    def _make(**overrides: object) -> SensorReading:
        voltage = float(overrides.pop("soil_voltage", 2.0))  # type: ignore[arg-type]
        if "soil_adc" in overrides:
            soil_adc = overrides.pop("soil_adc")
        else:
            soil_adc = int(round(voltage / 3.3 * 4095))
        defaults: dict[str, object] = dict(
            timestamp=datetime(2026, 1, 1, 0, 0, 0),
            soil_adc=soil_adc,
            soil_voltage=voltage,
            air_temp_c=25.0,
            air_rh=55.0,
            lux=10_000.0,
            pressure_hpa=1013.0,
            irrigation_event=False,
            water_ml=0.0,
        )
        defaults.update(overrides)
        return SensorReading(**defaults)  # type: ignore[arg-type]

    return _make


@pytest.fixture
def sim_readings() -> list[SensorReading]:
    """A small, deterministic simulated stream that includes one irrigation."""
    return generate_readings(SimulatorConfig(steps=150, seed=7))
