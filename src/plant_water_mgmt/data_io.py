"""CSV read / write and column validation — the single I/O authority.

Every file touch goes through here so the rest of the codebase deals only in
typed objects (:class:`SensorReading`, :class:`ModelRecord`) or DataFrames, and
column validation lives in exactly one place.

* :func:`read_readings` / :func:`write_readings` — typed raw-sample I/O.
* :func:`write_records` — persist processed :class:`ModelRecord` output.
* :func:`read_records_df` — load processed output as a DataFrame for plotting.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from pathlib import Path

import pandas as pd

from plant_water_mgmt.schema import (
    MODEL_COLUMNS,
    RAW_COLUMNS,
    ModelRecord,
    SensorReading,
)


class SchemaError(ValueError):
    """Raised when a CSV is missing required columns."""


def _require_columns(df: pd.DataFrame, required: Sequence[str], path: Path) -> None:
    missing = [c for c in required if c not in df.columns]
    if missing:
        raise SchemaError(
            f"{path} is missing required column(s): {', '.join(missing)}. "
            f"Expected at least: {', '.join(required)}."
        )


def read_readings(path: str | Path) -> list[SensorReading]:
    """Load raw sensor samples from CSV into typed :class:`SensorReading`s.

    Raises :class:`SchemaError` if any required column is absent.
    """
    path = Path(path)
    df = pd.read_csv(path)
    _require_columns(df, RAW_COLUMNS, path)
    rows = df[list(RAW_COLUMNS)].to_dict(orient="records")
    return [SensorReading.from_row(row) for row in rows]


def write_readings(readings: Iterable[SensorReading], path: str | Path) -> Path:
    """Write typed sensor samples to CSV in canonical column order."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame([r.to_row() for r in readings], columns=list(RAW_COLUMNS))
    df.to_csv(path, index=False)
    return path


def write_records(records: Iterable[ModelRecord], path: str | Path) -> Path:
    """Write processed model output to CSV in canonical column order."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    df = pd.DataFrame([r.to_row() for r in records], columns=list(MODEL_COLUMNS))
    df.to_csv(path, index=False)
    return path


def read_records_df(path: str | Path) -> pd.DataFrame:
    """Load processed model output as a DataFrame (timestamps parsed).

    Used by the plotting layer, which is naturally DataFrame-oriented.
    """
    path = Path(path)
    df = pd.read_csv(path)
    _require_columns(df, MODEL_COLUMNS, path)
    df["timestamp"] = pd.to_datetime(df["timestamp"])
    return df
