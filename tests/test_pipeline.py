"""Integration tests for the end-to-end pipeline."""

from __future__ import annotations

from plant_water_mgmt.data_io import read_records_df, write_records
from plant_water_mgmt.pipeline import run_pipeline
from plant_water_mgmt.schema import MODEL_COLUMNS, RecoveryPhase


def test_pipeline_preserves_sample_count(sim_readings) -> None:
    records = run_pipeline(sim_readings)
    assert len(records) == len(sim_readings)


def test_derived_quantities_stay_in_unit_range(sim_readings) -> None:
    records = run_pipeline(sim_readings)
    for r in records:
        assert 0.0 <= r.normalized_moisture <= 1.0
        assert 0.0 <= r.confidence <= 1.0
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
