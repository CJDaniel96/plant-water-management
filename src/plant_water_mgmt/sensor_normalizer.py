"""Map raw capacitive-sensor output to a normalized moisture value in [0, 1].

v1 scope: a deliberately simple **min-max calibration** between two raw
reference points. No temperature compensation, no per-soil models — those are
left as TODOs.

Polarity note: the DFRobot Gravity capacitive sensor reads *higher* when dry
and *lower* when wet, so ``dry_reference > wet_reference``. The formula below
handles that inversion naturally, and also works for a non-inverted source as
long as the two references are set accordingly.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from plant_water_mgmt.schema import SensorReading


@dataclass(slots=True)
class NormalizerConfig:
    """Calibration for :class:`SensorNormalizer`.

    Defaults assume a 3.3 V system: ~3.0 V in dry air, ~1.2 V saturated.
    """

    source: str = "soil_voltage"  # which SensorReading field to read ("soil_adc" also valid)
    dry_reference: float = 3.0    # raw value when fully dry (maps to 0.0)
    wet_reference: float = 1.2    # raw value when saturated (maps to 1.0)
    clamp: bool = True            # clamp result into [0, 1]


class SensorNormalizer:
    """Stateless min-max normalizer.

    It carries no per-sample state, so a single instance can be reused across an
    entire stream. The recovery calibrator may later hand it an updated
    ``wet_reference`` to close the calibration loop (see TODO below).
    """

    def __init__(self, config: NormalizerConfig | None = None) -> None:
        self.config = config or NormalizerConfig()

    def normalize_value(self, raw: float, *, clamp: bool | None = None) -> float:
        """Normalize a raw scalar; optionally override configured clamping."""
        if not math.isfinite(float(raw)):
            return float("nan")
        span = self.config.dry_reference - self.config.wet_reference
        if span == 0:
            # Degenerate calibration; avoid divide-by-zero. Treat as fully dry.
            return 0.0
        moisture = (self.config.dry_reference - raw) / span
        should_clamp = self.config.clamp if clamp is None else clamp
        if should_clamp:
            moisture = min(1.0, max(0.0, moisture))
        return moisture

    def normalize(self, reading: SensorReading) -> float:
        """Normalize the configured source field of a :class:`SensorReading`."""
        raw = getattr(reading, self.config.source)
        return self.normalize_value(float(raw))

    def set_wet_reference(self, wet_reference: float) -> None:
        """Update the wet calibration point (closed-loop recovery recalibration).

        The :class:`~plant_water_mgmt.recovery_calibrator.RecoveryCalibrator`
        adapts a wet baseline as the sensor drifts; the pipeline feeds it back
        here through this explicit method rather than reaching into ``config``,
        so the coupling stays visible and testable. Non-finite values are
        ignored so a missing sample never corrupts the calibration.
        """
        if math.isfinite(float(wet_reference)):
            self.config.wet_reference = float(wet_reference)


# TODO(codex): replace min-max with the patent's calibration model.
#   - temperature/humidity compensation of the raw capacitance reading,
#   - per-soil-type transfer curves (not strictly linear),
#   - the closed-loop hook now exists (`set_wet_reference`); make the
#     recalibration itself smarter (also adapt the dry reference, guard against
#     drifting on noise) instead of a plain EMA nudge from the calibrator.
