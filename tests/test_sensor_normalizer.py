"""Unit tests for the min-max sensor normalizer."""

from __future__ import annotations

import pytest

from plant_water_mgmt.sensor_normalizer import NormalizerConfig, SensorNormalizer


def test_reference_points_map_to_endpoints() -> None:
    norm = SensorNormalizer(NormalizerConfig(dry_reference=3.0, wet_reference=1.2))
    assert norm.normalize_value(3.0) == pytest.approx(0.0)  # dry → 0
    assert norm.normalize_value(1.2) == pytest.approx(1.0)  # wet → 1
    assert norm.normalize_value(2.1) == pytest.approx(0.5)  # midpoint → 0.5


def test_clamps_outside_reference_band() -> None:
    norm = SensorNormalizer(NormalizerConfig(dry_reference=3.0, wet_reference=1.2))
    assert norm.normalize_value(3.5) == 0.0  # drier than dry reference
    assert norm.normalize_value(0.8) == 1.0  # wetter than wet reference


def test_clamp_can_be_disabled() -> None:
    norm = SensorNormalizer(
        NormalizerConfig(dry_reference=3.0, wet_reference=1.2, clamp=False)
    )
    assert norm.normalize_value(3.6) < 0.0


def test_normalize_uses_configured_source(make_reading) -> None:
    norm = SensorNormalizer(
        NormalizerConfig(source="soil_adc", dry_reference=4000, wet_reference=1500)
    )
    reading = make_reading(soil_adc=1500, soil_voltage=1.2)
    assert norm.normalize(reading) == pytest.approx(1.0)


def test_degenerate_calibration_does_not_crash() -> None:
    norm = SensorNormalizer(NormalizerConfig(dry_reference=2.0, wet_reference=2.0))
    assert norm.normalize_value(2.0) == 0.0  # no divide-by-zero
