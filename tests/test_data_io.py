"""Unit tests for CSV I/O and schema validation."""

from __future__ import annotations

from datetime import datetime

import pandas as pd
import pytest

from plant_water_mgmt.data_io import (
    SchemaError,
    read_readings,
    read_records_df,
    write_readings,
    write_records,
)
from plant_water_mgmt.pipeline import run_pipeline
from plant_water_mgmt.schema import MISSING_ADC, MODEL_COLUMNS, SensorReading


def _sample_readings() -> list[SensorReading]:
    return [
        SensorReading(
            timestamp=datetime(2026, 1, 1, 0, 0, 0),
            soil_adc=2480, soil_voltage=2.0, air_temp_c=25.0, air_rh=55.0,
            lux=10_000.0, pressure_hpa=1013.0, irrigation_event=False, water_ml=0.0,
        ),
        SensorReading(
            timestamp=datetime(2026, 1, 1, 0, 1, 0),
            soil_adc=1860, soil_voltage=1.5, air_temp_c=26.0, air_rh=60.0,
            lux=12_000.0, pressure_hpa=1012.5, irrigation_event=True, water_ml=200.0,
        ),
    ]


def test_readings_round_trip(tmp_path) -> None:
    readings = _sample_readings()
    path = write_readings(readings, tmp_path / "raw.csv")
    loaded = read_readings(path)
    assert loaded == readings  # dataclass equality across every field


def test_missing_column_raises_schema_error(tmp_path) -> None:
    df = pd.DataFrame({"timestamp": ["2026-01-01T00:00:00"], "soil_adc": [2480]})
    path = tmp_path / "broken.csv"
    df.to_csv(path, index=False)
    with pytest.raises(SchemaError):
        read_readings(path)


def test_missing_soil_adc_cell_loads_without_crashing(tmp_path) -> None:
    path = write_readings(_sample_readings(), tmp_path / "raw.csv")
    # Blank one soil_adc cell to mimic a partial real-world ESP32 row.
    df = pd.read_csv(path)
    df.loc[0, "soil_adc"] = None
    df.to_csv(path, index=False)
    loaded = read_readings(path)  # must not raise
    assert loaded[0].soil_adc == MISSING_ADC


def test_records_written_with_canonical_columns(tmp_path) -> None:
    records = run_pipeline(_sample_readings())
    path = write_records(records, tmp_path / "out.csv")
    df = read_records_df(path)
    assert list(df.columns) == list(MODEL_COLUMNS)
    assert len(df) == len(records)
    assert pd.api.types.is_datetime64_any_dtype(df["timestamp"])
