"""Core data structures shared across the pipeline.

We use **stdlib dataclasses** (not pydantic) on purpose: the data model stays
transparent and dependency-free, which matches the project's "no large
frameworks" constraint. Validation of *external* input (CSV columns, types)
lives in :mod:`plant_water_mgmt.data_io`, so these classes remain pure data
carriers.

Two record types matter:

* :class:`SensorReading` — one raw sample exactly as the ESP32 firmware emits
  it.
* :class:`ModelRecord` — a fully processed timestep: the raw passthrough plus
  every derived quantity the model produced. This is what we persist for
  plotting and patent evidence.

The ``*_COLUMNS`` tuples define the canonical CSV column order and are the
single source of truth for serialization in :mod:`plant_water_mgmt.data_io`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any, Mapping

# Sentinel stored in ``SensorReading.soil_adc`` when the ADC cell is absent in a
# real CSV. ADC counts are 0..4095, so a negative value is unambiguously
# "missing" and is caught downstream by the normalizer/confidence range checks.
MISSING_ADC: int = -1


class RecoveryPhase(str, Enum):
    """Lifecycle of the soil-moisture signal around an irrigation event.

    The recovery calibrator walks a reading through these phases:
    ``STABLE`` → (irrigation) → ``TRANSIENT`` → ``RECOVERING`` → either
    ``SETTLED`` or ``DEGRADED`` → ``STABLE``.
    """

    STABLE = "stable"          # baseline operation, no recent irrigation
    TRANSIENT = "transient"    # immediately after irrigation; signal spiking
    RECOVERING = "recovering"  # rising / settling toward a new wet baseline
    SETTLED = "settled"        # recovery complete; baseline candidate confirmed
    DEGRADED = "degraded"      # recovery exceeded max duration without settling


class WateringDecision(str, Enum):
    """Discrete action recommended by the irrigation policy."""

    HOLD = "hold"          # soil is wet enough; do nothing
    MONITOR = "monitor"    # uncertain — keep watching, do not act yet
    IRRIGATE = "irrigate"  # soil is dry and confidence is sufficient


def _parse_datetime(value: Any) -> datetime:
    """Coerce a CSV cell (str / datetime / pandas Timestamp) into ``datetime``."""
    if isinstance(value, datetime):
        return value
    # pandas Timestamp and numpy datetime64 both expose ``to_pydatetime``.
    to_py = getattr(value, "to_pydatetime", None)
    if callable(to_py):
        return to_py()
    return datetime.fromisoformat(str(value))


def _parse_bool(value: Any) -> bool:
    """Coerce a CSV cell into ``bool``, tolerating ``"True"``/``"1"``/``1.0``."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def _parse_adc(value: Any) -> int:
    """Coerce an ADC cell to ``int``; a missing/NaN cell becomes ``MISSING_ADC``.

    ``soil_adc`` is the only integer field, so a blank cell in a real ESP32 CSV
    would otherwise crash ``int(round(float("nan")))``. The float sensor fields
    already tolerate NaN, so this keeps ingestion uniformly missing-tolerant.
    """
    try:
        number = float(value)
    except (TypeError, ValueError):
        return MISSING_ADC
    if not math.isfinite(number):
        return MISSING_ADC
    return int(round(number))


@dataclass(slots=True)
class SensorReading:
    """One raw observation as delivered by the ESP32 firmware.

    Units mirror the hardware:

    * ``soil_adc`` — 12-bit ADC count (0..4095) from the capacitive sensor, or
      :data:`MISSING_ADC` (-1) when the cell was absent in the source CSV.
    * ``soil_voltage`` — analog voltage (V) for the same sample.
    * ``air_temp_c`` / ``air_rh`` — HTU21D temperature (°C) and humidity (%RH).
    * ``lux`` — BH1750 illuminance.
    * ``pressure_hpa`` — BMP180 barometric pressure (hPa).
    * ``irrigation_event`` — ``True`` on the sample where water was applied.
    * ``water_ml`` — volume applied on that sample (0 otherwise).
    """

    timestamp: datetime
    soil_adc: int
    soil_voltage: float
    air_temp_c: float
    air_rh: float
    lux: float
    pressure_hpa: float
    irrigation_event: bool = False
    water_ml: float = 0.0

    @classmethod
    def from_row(cls, row: Mapping[str, Any]) -> "SensorReading":
        """Build a reading from a CSV row, coercing every field to its type."""
        return cls(
            timestamp=_parse_datetime(row["timestamp"]),
            soil_adc=_parse_adc(row["soil_adc"]),
            soil_voltage=float(row["soil_voltage"]),
            air_temp_c=float(row["air_temp_c"]),
            air_rh=float(row["air_rh"]),
            lux=float(row["lux"]),
            pressure_hpa=float(row["pressure_hpa"]),
            irrigation_event=_parse_bool(row["irrigation_event"]),
            water_ml=float(row["water_ml"]),
        )

    def to_row(self) -> dict[str, Any]:
        """Serialize to a flat dict in :data:`RAW_COLUMNS` order for CSV output."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "soil_adc": self.soil_adc,
            "soil_voltage": self.soil_voltage,
            "air_temp_c": self.air_temp_c,
            "air_rh": self.air_rh,
            "lux": self.lux,
            "pressure_hpa": self.pressure_hpa,
            "irrigation_event": bool(self.irrigation_event),
            "water_ml": self.water_ml,
        }


@dataclass(slots=True)
class ModelRecord:
    """A processed timestep: raw passthrough + every derived model quantity.

    The derived block is what differentiates the patent method:

    * ``normalized_moisture`` — raw observation mapped to [0, 1].
    * ``confidence`` — observation trust in [0, 1] (see ``confidence_model``).
    * ``estimated_moisture`` — confidence-weighted state estimate in [0, 1].
    * ``recovery_phase`` — where this sample sits in the irrigation recovery.
    * ``wet_baseline`` / ``dry_baseline`` — calibration references in raw units;
      ``wet_baseline`` is adapted over time by the recovery calibrator.
    * ``confidence_*`` — decomposed confidence factors for debugging/ablation.
    * ``recovery_*`` — settle-detection diagnostics for patent figures.
    * ``watering_score`` / ``watering_decision`` — the canonical proposed-method
      output. These intentionally mirror ``proposed_watering_score`` /
      ``proposed_watering_decision``; the ``proposed_*`` / ``traditional_*`` pair
      exists so the side-by-side comparison reads explicitly in evidence tables.
    * ``traditional_*`` and ``proposed_*`` — side-by-side decision comparison.
    """

    # --- raw passthrough (mirrors SensorReading) ---
    timestamp: datetime
    soil_adc: int
    soil_voltage: float
    air_temp_c: float
    air_rh: float
    lux: float
    pressure_hpa: float
    irrigation_event: bool
    water_ml: float
    # --- derived ---
    normalized_moisture: float
    confidence: float
    confidence_range: float
    confidence_stability: float
    confidence_recovery: float
    confidence_environment: float
    confidence_missing_data: float
    estimated_moisture: float
    recovery_phase: RecoveryPhase
    recovery_samples_since_event: int
    recovery_stability: float
    recovery_plateau_raw: float
    recovery_degraded: bool
    wet_baseline: float
    dry_baseline: float
    watering_score: float
    watering_decision: WateringDecision
    traditional_watering_score: float
    traditional_watering_decision: WateringDecision
    proposed_watering_score: float
    proposed_watering_decision: WateringDecision
    decision_disagreement: bool

    def to_row(self) -> dict[str, Any]:
        """Serialize to a flat dict in :data:`MODEL_COLUMNS` order for CSV output."""
        return {
            "timestamp": self.timestamp.isoformat(),
            "soil_adc": self.soil_adc,
            "soil_voltage": self.soil_voltage,
            "air_temp_c": self.air_temp_c,
            "air_rh": self.air_rh,
            "lux": self.lux,
            "pressure_hpa": self.pressure_hpa,
            "irrigation_event": bool(self.irrigation_event),
            "water_ml": self.water_ml,
            "normalized_moisture": self.normalized_moisture,
            "confidence": self.confidence,
            "confidence_range": self.confidence_range,
            "confidence_stability": self.confidence_stability,
            "confidence_recovery": self.confidence_recovery,
            "confidence_environment": self.confidence_environment,
            "confidence_missing_data": self.confidence_missing_data,
            "estimated_moisture": self.estimated_moisture,
            "recovery_phase": self.recovery_phase.value,
            "recovery_samples_since_event": self.recovery_samples_since_event,
            "recovery_stability": self.recovery_stability,
            "recovery_plateau_raw": self.recovery_plateau_raw,
            "recovery_degraded": bool(self.recovery_degraded),
            "wet_baseline": self.wet_baseline,
            "dry_baseline": self.dry_baseline,
            "watering_score": self.watering_score,
            "watering_decision": self.watering_decision.value,
            "traditional_watering_score": self.traditional_watering_score,
            "traditional_watering_decision": self.traditional_watering_decision.value,
            "proposed_watering_score": self.proposed_watering_score,
            "proposed_watering_decision": self.proposed_watering_decision.value,
            "decision_disagreement": bool(self.decision_disagreement),
        }


# Canonical CSV column order. data_io validates against / writes in this order.
RAW_COLUMNS: tuple[str, ...] = (
    "timestamp",
    "soil_adc",
    "soil_voltage",
    "air_temp_c",
    "air_rh",
    "lux",
    "pressure_hpa",
    "irrigation_event",
    "water_ml",
)

MODEL_COLUMNS: tuple[str, ...] = RAW_COLUMNS + (
    "normalized_moisture",
    "confidence",
    "confidence_range",
    "confidence_stability",
    "confidence_recovery",
    "confidence_environment",
    "confidence_missing_data",
    "estimated_moisture",
    "recovery_phase",
    "recovery_samples_since_event",
    "recovery_stability",
    "recovery_plateau_raw",
    "recovery_degraded",
    "wet_baseline",
    "dry_baseline",
    "watering_score",
    "watering_decision",
    "traditional_watering_score",
    "traditional_watering_decision",
    "proposed_watering_score",
    "proposed_watering_decision",
    "decision_disagreement",
)
