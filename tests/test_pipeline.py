"""Integration tests for the end-to-end pipeline."""

from __future__ import annotations

import math

from plant_water_mgmt.data_io import read_records_df, write_records
from plant_water_mgmt.pipeline import PipelineConfig, run_pipeline
from plant_water_mgmt.schema import MODEL_COLUMNS, RecoveryPhase, WateringDecision
from plant_water_mgmt.simulator import SimulatorConfig, generate_readings


def test_pipeline_preserves_sample_count(sim_readings) -> None:
    records = run_pipeline(sim_readings)
    assert len(records) == len(sim_readings)


def test_derived_quantities_stay_in_unit_range(sim_readings) -> None:
    records = run_pipeline(sim_readings)
    for r in records:
        assert 0.0 <= r.normalized_moisture <= 1.0
        assert 0.0 <= r.confidence <= 1.0
        assert 0.0 <= r.confidence_range <= 1.0
        assert 0.0 <= r.confidence_stability <= 1.0
        assert 0.0 <= r.confidence_recovery <= 1.0
        assert 0.0 <= r.confidence_environment <= 1.0
        assert 0.0 <= r.confidence_missing_data <= 1.0
        assert 0.0 <= r.estimated_moisture <= 1.0
        assert 0.0 <= r.watering_score <= 1.0


def test_irrigation_triggers_recovery_phase(sim_readings) -> None:
    records = run_pipeline(sim_readings)
    phases = {r.recovery_phase for r in records}
    # At least one sample must leave STABLE after the irrigation event.
    assert phases - {RecoveryPhase.STABLE}


def test_pipeline_output_serializes(tmp_path, sim_readings) -> None:
    records = run_pipeline(sim_readings)
    path = write_records(records, tmp_path / "model_output.csv")
    df = read_records_df(path)
    assert list(df.columns) == list(MODEL_COLUMNS)
    assert len(df) == len(records)


def test_missing_data_does_not_make_estimated_moisture_nan(make_reading) -> None:
    readings = [
        make_reading(soil_voltage=float("nan"), soil_adc=0),
        make_reading(soil_voltage=2.0),
    ]
    records = run_pipeline(readings)
    assert records[0].confidence_missing_data == 0.0
    assert all(not math.isnan(r.estimated_moisture) for r in records)


def test_range_confidence_uses_unclamped_observation(make_reading) -> None:
    record = run_pipeline([make_reading(soil_voltage=0.8)])[0]
    assert record.normalized_moisture == 1.0
    assert record.confidence_range < 1.0


def test_run_pipeline_does_not_mutate_shared_config(sim_readings) -> None:
    cfg = PipelineConfig()
    original_wet = cfg.normalizer.wet_reference
    first = run_pipeline(sim_readings, cfg)
    # Closed-loop recalibration must not leak into the caller's config ...
    assert cfg.normalizer.wet_reference == original_wet
    # ... so re-running with the same config object reproduces identical output.
    second = run_pipeline(sim_readings, cfg)
    assert [r.to_row() for r in first] == [r.to_row() for r in second]


def test_pipeline_survives_simulated_missing_values() -> None:
    readings = generate_readings(
        SimulatorConfig(steps=120, seed=9, missing_value_rate=0.3)
    )
    records = run_pipeline(readings)
    # NaN soil readings must not poison the estimate ...
    assert all(math.isfinite(r.estimated_moisture) for r in records)
    # ... and must be reflected as zero missing-data confidence on those samples.
    assert any(r.confidence_missing_data == 0.0 for r in records)


def test_transient_spike_does_not_cause_repeated_proposed_irrigation() -> None:
    cfg = SimulatorConfig(
        steps=130,
        seed=21,
        irrigation_step=40,
        start_moisture=0.30,
        dry_decline_per_step=0.001,
        noise_std=0.0,
        transient_spike=0.45,
        missing_rate=0.0,
    )
    records = run_pipeline(generate_readings(cfg))
    event_idx = next(i for i, r in enumerate(records) if r.irrigation_event)
    recovery_window = records[event_idx:event_idx + 18]
    proposed = [r.proposed_watering_decision for r in recovery_window]
    assert WateringDecision.IRRIGATE not in proposed
