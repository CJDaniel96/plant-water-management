"""Confidence-weighted moisture state estimator.

The core update rule (the patent's confidence weighting) is:

    M_t = (1 - alpha * c) * M_{t-1} + (alpha * c) * observation

where ``c`` is the observation confidence in [0, 1] and ``alpha`` sets the
maximum responsiveness. When confidence is 0 the estimate is held; when
confidence is 1 it moves toward the observation at full ``alpha``.

This module works purely on floats and holds no schema dependency, so it is
trivially testable. It is intentionally a complete, working v1 — the richer
TODOs (adaptive ``alpha``, drift handling) are noted at the bottom.
"""

from __future__ import annotations

from dataclasses import dataclass
import math


def _clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def _is_finite(value: float) -> bool:
    return math.isfinite(float(value))


def _clip(value: float, bounds: tuple[float, float]) -> float:
    lo, hi = bounds
    if lo > hi:
        lo, hi = hi, lo
    return min(hi, max(lo, value))


@dataclass(slots=True)
class EstimatorConfig:
    """Tunables for :class:`MoistureEstimator`."""

    alpha: float = 0.5                 # max step fraction toward a fully-trusted observation
    initial_estimate: float | None = None  # if None, seed with the first observation
    missing_initial_estimate: float = 0.5  # safe seed if the first observation is missing
    confidence_clip: tuple[float, float] = (0.0, 1.0)
    max_update_step: float | None = None   # optional per-sample delta limit


class MoistureEstimator:
    """Stateful exponential estimator weighted by per-sample confidence."""

    def __init__(self, config: EstimatorConfig | None = None) -> None:
        self.config = config or EstimatorConfig()
        self._estimate: float | None = self.config.initial_estimate

    @property
    def estimate(self) -> float | None:
        """Current estimate, or ``None`` before the first :meth:`update`."""
        return self._estimate

    def update(self, observation: float, confidence: float) -> float:
        """Fold one observation into the estimate and return the new value."""
        if not _is_finite(observation):
            if self._estimate is None:
                self._estimate = _clamp01(self.config.missing_initial_estimate)
            return self._estimate

        observation = _clamp01(observation)
        if self._estimate is None:
            # First sample: adopt it directly so we start from real data.
            self._estimate = observation
            return self._estimate

        c = 0.0 if not _is_finite(confidence) else _clip(confidence, self.config.confidence_clip)
        c = _clamp01(c)
        alpha = _clamp01(self.config.alpha)
        weight = alpha * c
        candidate = (1.0 - weight) * self._estimate + weight * observation
        if self.config.max_update_step is not None and self.config.max_update_step >= 0:
            max_delta = self.config.max_update_step
            delta = candidate - self._estimate
            delta = min(max_delta, max(-max_delta, delta))
            candidate = self._estimate + delta
        self._estimate = _clamp01(candidate)
        return self._estimate


# TODO(codex): extend the estimator toward the full patent method.
#   - adaptive alpha (faster adaptation right after a confirmed irrigation,
#     slower during steady drying),
#   - explicit process/measurement noise model (a 1-D Kalman filter is a
#     natural drop-in for this update rule),
#   - track an uncertainty/variance alongside the point estimate.
