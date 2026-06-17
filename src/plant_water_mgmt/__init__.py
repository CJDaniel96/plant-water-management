"""Plant water management — confidence-weighted moisture estimation prototype.

This package is the software skeleton for the patent prototype:
"A plant water management method, system and electronic device based on
observation-confidence weighting and post-irrigation recovery calibration."

The public surface is intentionally small. Most callers only need:

- :func:`plant_water_mgmt.pipeline.run_pipeline` to turn raw sensor readings
  into model records, and
- the dataclasses in :mod:`plant_water_mgmt.schema` to describe the data.

See ``docs/architecture.md`` for the module map and ``docs/data_flow.md`` for
how a single sample travels through the system.
"""

from __future__ import annotations

__version__ = "0.1.0"

from plant_water_mgmt.schema import (
    ModelRecord,
    RecoveryPhase,
    SensorReading,
    WateringDecision,
)

__all__ = [
    "__version__",
    "ModelRecord",
    "RecoveryPhase",
    "SensorReading",
    "WateringDecision",
]
