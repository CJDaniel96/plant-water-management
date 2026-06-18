"""Observation-confidence model — the heart of the patent method (v1 baseline).

Given a reading, its normalized moisture, and the current recovery phase, the
model produces a **confidence score in [0, 1]** describing how much we should
trust this observation. The estimator then weights the observation by this
score.

This v1 ships an explicit, interpretable baseline that multiplies five factors:

1. ``range``       — is the value physically plausible?
2. ``stability``   — is it consistent with the recent short-term trend?
3. ``recovery``    — are we in a post-irrigation transient (low trust)?
4. ``environment`` — are the environmental sensors sane?
5. ``missing``     — is the sample complete and on-time?

Factors are returned *decomposed* (:class:`ConfidenceFactors`) so they can be
logged for patent evidence and ablation studies. The real weighting model is a
TODO for Codex.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime
import math
from statistics import fmean
from typing import Protocol

from plant_water_mgmt.schema import RecoveryPhase, SensorReading


def _clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def _is_finite(value: float) -> bool:
    return math.isfinite(float(value))


@dataclass(slots=True)
class ConfidenceConfig:
    """Tunables for :class:`BaselineConfidenceModel`."""

    # (1) plausibility: how far outside [0, 1] before confidence hits zero.
    range_margin: float = 0.2
    # (2) stability: max believable change per sample (normalized units).
    max_plausible_step: float = 0.15
    stability_window: int = 5
    # (3) recovery: trust caps while the signal is unsettled after irrigation.
    transient_confidence: float = 0.2
    recovering_confidence_cap: float = 0.6
    settled_confidence: float = 0.9
    degraded_confidence: float = 0.35
    # (4) environment: plausible ranges for the auxiliary sensors.
    temp_valid_range: tuple[float, float] = (-10.0, 60.0)
    rh_valid_range: tuple[float, float] = (0.0, 100.0)
    lux_valid_range: tuple[float, float] = (0.0, 150_000.0)
    pressure_valid_range: tuple[float, float] = (850.0, 1100.0)
    environment_penalty: float = 0.5  # multiplier applied when a sensor is out of range
    # (5) missing data: NaN values or timestamp gaps lower observation trust.
    missing_value_confidence: float = 0.0
    expected_interval_s: float | None = 60.0
    max_interval_multiplier: float = 1.5
    gap_confidence_floor: float = 0.35
    gap_decay_intervals: float = 4.0


@dataclass(slots=True)
class ConfidenceFactors:
    """Decomposed confidence so each contribution stays auditable."""

    range_factor: float
    stability_factor: float
    recovery_factor: float
    environment_factor: float
    missing_data_factor: float

    @property
    def score(self) -> float:
        """Aggregate confidence in [0, 1] (product of the five factors)."""
        return _clamp01(
            self.range_factor
            * self.stability_factor
            * self.recovery_factor
            * self.environment_factor
            * self.missing_data_factor
        )


class ConfidenceModel(Protocol):
    """Interface every confidence model must satisfy.

    Implementations may be stateful (the baseline tracks a short history), so
    one instance corresponds to one sensor stream.
    """

    def score(
        self,
        *,
        reading: SensorReading,
        normalized: float,
        phase: RecoveryPhase,
    ) -> ConfidenceFactors: ...


@dataclass(slots=True)
class BaselineConfidenceModel:
    """Interpretable multiplicative baseline confidence model."""

    config: ConfidenceConfig = field(default_factory=ConfidenceConfig)
    _history: deque[float] = field(init=False, repr=False)
    _last_timestamp: datetime | None = field(init=False, default=None, repr=False)

    def __post_init__(self) -> None:
        self._history = deque(maxlen=self.config.stability_window)

    def score(
        self,
        *,
        reading: SensorReading,
        normalized: float,
        phase: RecoveryPhase,
    ) -> ConfidenceFactors:
        factors = ConfidenceFactors(
            range_factor=self._range_factor(normalized),
            stability_factor=self._stability_factor(normalized),
            recovery_factor=self._recovery_factor(phase),
            environment_factor=self._environment_factor(reading),
            missing_data_factor=self._missing_data_factor(reading, normalized),
        )
        # Record after scoring so a sample is never compared against itself, and
        # never let missing/NaN values poison future stability checks.
        if (
            _is_finite(normalized)
            and factors.range_factor > 0.0
            and factors.missing_data_factor > 0.0
        ):
            self._history.append(normalized)
        self._last_timestamp = reading.timestamp
        return factors

    # --- individual factors -------------------------------------------------

    def _range_factor(self, normalized: float) -> float:
        """1.0 inside [0, 1]; decays linearly to 0 across ``range_margin``."""
        if not _is_finite(normalized):
            return 0.0
        if normalized < 0.0:
            distance = -normalized
        elif normalized > 1.0:
            distance = normalized - 1.0
        else:
            return 1.0
        if self.config.range_margin <= 0:
            return 0.0
        return _clamp01(1.0 - distance / self.config.range_margin)

    def _stability_factor(self, normalized: float) -> float:
        """Penalize jumps larger than ``max_plausible_step`` vs. recent mean."""
        if not _is_finite(normalized):
            return 0.0
        if not self._history:
            return 1.0
        reference = fmean(self._history)
        jump = abs(normalized - reference)
        step = self.config.max_plausible_step
        if step <= 0 or jump <= step:
            return 1.0
        return _clamp01(1.0 - (jump - step) / step)

    def _recovery_factor(self, phase: RecoveryPhase) -> float:
        if phase is RecoveryPhase.TRANSIENT:
            return _clamp01(self.config.transient_confidence)
        if phase is RecoveryPhase.RECOVERING:
            return _clamp01(self.config.recovering_confidence_cap)
        if phase is RecoveryPhase.SETTLED:
            return _clamp01(self.config.settled_confidence)
        if phase is RecoveryPhase.DEGRADED:
            return _clamp01(self.config.degraded_confidence)
        return 1.0  # STABLE

    def _environment_factor(self, reading: SensorReading) -> float:
        factor = 1.0
        checks = (
            (reading.air_temp_c, self.config.temp_valid_range),
            (reading.air_rh, self.config.rh_valid_range),
            (reading.lux, self.config.lux_valid_range),
            (reading.pressure_hpa, self.config.pressure_valid_range),
        )
        for value, valid_range in checks:
            if not self._value_in_range(value, valid_range):
                factor *= self.config.environment_penalty
        return _clamp01(factor)

    def _missing_data_factor(self, reading: SensorReading, normalized: float) -> float:
        factor = 1.0
        core_values = (normalized, reading.soil_voltage, float(reading.soil_adc))
        if not all(_is_finite(value) for value in core_values):
            factor *= self.config.missing_value_confidence

        expected = self.config.expected_interval_s
        if self._last_timestamp is not None and expected is not None and expected > 0:
            gap_s = (reading.timestamp - self._last_timestamp).total_seconds()
            allowed_gap = expected * self.config.max_interval_multiplier
            if gap_s > allowed_gap:
                excess_intervals = (gap_s - allowed_gap) / expected
                severity = min(1.0, excess_intervals / self.config.gap_decay_intervals)
                gap_factor = 1.0 - severity * (1.0 - self.config.gap_confidence_floor)
                factor *= gap_factor
        return _clamp01(factor)

    @staticmethod
    def _value_in_range(value: float, valid_range: tuple[float, float]) -> bool:
        if not _is_finite(value):
            return False
        lo, hi = valid_range
        return lo <= value <= hi


# TODO(codex): replace the multiplicative baseline with the patent model.
#   - learned / Bayesian weighting of the factors instead of a flat product,
#   - sensor-fusion cross-checks (e.g. moisture rising while RH falls is
#     suspicious), and calibrated probabilities rather than heuristic factors.
