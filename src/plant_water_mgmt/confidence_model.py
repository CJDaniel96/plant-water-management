"""Observation-confidence model — the heart of the patent method (v1 baseline).

Given a reading, its normalized moisture, and the current recovery phase, the
model produces a **confidence score in [0, 1]** describing how much we should
trust this observation. The estimator then weights the observation by this
score.

This v1 ships an explicit, interpretable baseline that multiplies four factors:

1. ``range``       — is the value physically plausible?
2. ``stability``   — is it consistent with the recent short-term trend?
3. ``recovery``    — are we in a post-irrigation transient (low trust)?
4. ``environment`` — are the environmental sensors sane?

Factors are returned *decomposed* (:class:`ConfidenceFactors`) so they can be
logged for patent evidence and ablation studies. The real weighting model is a
TODO for Codex.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import fmean
from typing import Protocol

from plant_water_mgmt.schema import RecoveryPhase, SensorReading


def _clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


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
    # (4) environment: plausible ranges for the auxiliary sensors.
    temp_valid_range: tuple[float, float] = (-10.0, 60.0)
    rh_valid_range: tuple[float, float] = (0.0, 100.0)
    environment_penalty: float = 0.5  # multiplier applied when a sensor is out of range


@dataclass(slots=True)
class ConfidenceFactors:
    """Decomposed confidence so each contribution stays auditable."""

    range_factor: float
    stability_factor: float
    recovery_factor: float
    environment_factor: float

    @property
    def score(self) -> float:
        """Aggregate confidence in [0, 1] (product of the four factors)."""
        return _clamp01(
            self.range_factor
            * self.stability_factor
            * self.recovery_factor
            * self.environment_factor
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
        )
        # Record *after* scoring so a sample is never compared against itself.
        self._history.append(normalized)
        return factors

    # --- individual factors -------------------------------------------------

    def _range_factor(self, normalized: float) -> float:
        """1.0 inside [0, 1]; decays linearly to 0 across ``range_margin``."""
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
            return self.config.transient_confidence
        if phase is RecoveryPhase.RECOVERING:
            return self.config.recovering_confidence_cap
        return 1.0  # STABLE / SETTLED

    def _environment_factor(self, reading: SensorReading) -> float:
        temp_lo, temp_hi = self.config.temp_valid_range
        rh_lo, rh_hi = self.config.rh_valid_range
        temp_ok = temp_lo <= reading.air_temp_c <= temp_hi
        rh_ok = rh_lo <= reading.air_rh <= rh_hi
        return 1.0 if (temp_ok and rh_ok) else self.config.environment_penalty


# TODO(codex): replace the multiplicative baseline with the patent model.
#   - learned / Bayesian weighting of the factors instead of a flat product,
#   - explicit time-gap penalty (confidence should drop when the sampling
#     interval is irregular or a reading is missing),
#   - sensor-fusion cross-checks (e.g. moisture rising while RH falls is
#     suspicious), and calibrated probabilities rather than heuristic factors.
