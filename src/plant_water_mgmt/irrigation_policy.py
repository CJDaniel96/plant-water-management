"""Irrigation policy — turns the estimate into a watering recommendation.

v1 is a transparent **rule-based baseline**, not the final optimization. It
emits two things:

* ``watering_score`` in [0, 1] — how urgently water is needed, from the moisture
  deficit scaled by an environmental-demand modifier (hot / bright → drier
  faster), and
* ``watering_decision`` — a discrete action.

Confidence gates the decision rather than the score: when confidence is low we
recommend ``MONITOR`` instead of acting on an untrustworthy estimate. This keeps
the "confidence-weighted" idea visible in the policy while leaving the real
optimization to Codex.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

from plant_water_mgmt.schema import SensorReading, WateringDecision


def _clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


def _is_finite(value: float) -> bool:
    return math.isfinite(float(value))


@dataclass(slots=True)
class PolicyConfig:
    """Tunables for :class:`IrrigationPolicy`."""

    dry_threshold: float = 0.35       # below this estimated moisture, consider watering
    critical_threshold: float = 0.20  # below this, irrigate even at modest score
    min_confidence: float = 0.40      # below this, never act — only MONITOR
    irrigate_score: float = 0.50      # score at/above which we irrigate
    hysteresis_margin: float = 0.05   # wet-enough margin before returning to HOLD
    irrigation_cooldown_samples: int = 10  # minimum samples between proposed irrigations
    # environmental demand modifiers (additive bumps to the score multiplier)
    high_lux: float = 20000.0
    high_lux_bonus: float = 0.10
    high_temp_c: float = 30.0
    high_temp_bonus: float = 0.10


@dataclass(slots=True)
class IrrigationAdvice:
    """Output of :meth:`IrrigationPolicy.decide`."""

    watering_score: float
    decision: WateringDecision
    traditional_watering_score: float
    traditional_decision: WateringDecision
    proposed_watering_score: float
    proposed_decision: WateringDecision
    decision_disagreement: bool


class IrrigationPolicy:
    """Rule-based watering policy plus a traditional-threshold comparison."""

    def __init__(self, config: PolicyConfig | None = None) -> None:
        self.config = config or PolicyConfig()
        self._cooldown_remaining = 0

    def decide(
        self,
        *,
        estimated_moisture: float,
        confidence: float,
        reading: SensorReading,
        observed_moisture: float | None = None,
    ) -> IrrigationAdvice:
        if self._cooldown_remaining > 0:
            self._cooldown_remaining -= 1
        if reading.irrigation_event:
            self._cooldown_remaining = max(
                self._cooldown_remaining,
                self.config.irrigation_cooldown_samples,
            )

        observed = estimated_moisture if observed_moisture is None else observed_moisture
        traditional_score = self._watering_score(observed, reading)
        traditional_decision = self._traditional_decision(observed, traditional_score)

        proposed_score = self._watering_score(estimated_moisture, reading)
        proposed_decision = self._proposed_decision(
            estimated_moisture,
            confidence,
            proposed_score,
        )
        if proposed_decision is WateringDecision.IRRIGATE:
            self._cooldown_remaining = self.config.irrigation_cooldown_samples

        return IrrigationAdvice(
            watering_score=proposed_score,
            decision=proposed_decision,
            traditional_watering_score=traditional_score,
            traditional_decision=traditional_decision,
            proposed_watering_score=proposed_score,
            proposed_decision=proposed_decision,
            decision_disagreement=traditional_decision is not proposed_decision,
        )

    # --- pieces -------------------------------------------------------------

    def _watering_score(self, estimated_moisture: float, reading: SensorReading) -> float:
        cfg = self.config
        if cfg.dry_threshold <= 0 or not _is_finite(estimated_moisture):
            return 0.0
        # Deficit: 0 when at/above the dry threshold, 1 when bone dry.
        deficit = _clamp01((cfg.dry_threshold - estimated_moisture) / cfg.dry_threshold)
        modifier = 1.0
        if reading.lux > cfg.high_lux:
            modifier += cfg.high_lux_bonus
        if reading.air_temp_c > cfg.high_temp_c:
            modifier += cfg.high_temp_bonus
        return _clamp01(deficit * modifier)

    def _traditional_decision(
        self,
        observed_moisture: float,
        score: float,
    ) -> WateringDecision:
        if not _is_finite(observed_moisture):
            return WateringDecision.MONITOR
        if observed_moisture <= self.config.critical_threshold:
            return WateringDecision.IRRIGATE
        if score >= self.config.irrigate_score:
            return WateringDecision.IRRIGATE
        return WateringDecision.HOLD

    def _proposed_decision(
        self,
        estimated_moisture: float,
        confidence: float,
        score: float,
    ) -> WateringDecision:
        cfg = self.config
        if not _is_finite(estimated_moisture) or not _is_finite(confidence):
            return WateringDecision.MONITOR
        if confidence < cfg.min_confidence:
            # Untrustworthy estimate — do not act on it.
            return WateringDecision.MONITOR
        if self._cooldown_remaining > 0 and (
            estimated_moisture <= cfg.critical_threshold or score >= cfg.irrigate_score
        ):
            return WateringDecision.MONITOR
        if estimated_moisture >= cfg.dry_threshold + cfg.hysteresis_margin:
            return WateringDecision.HOLD
        if estimated_moisture <= cfg.critical_threshold:
            return WateringDecision.IRRIGATE
        if score >= cfg.irrigate_score:
            return WateringDecision.IRRIGATE
        return WateringDecision.HOLD


# TODO(codex): replace the rule baseline with the patent decision method.
#   - cost-aware optimization (water budget, plant water-stress model),
#   - forecast-driven timing (don't irrigate right before expected rain / dusk),
#   - couple watering volume (water_ml) recommendation, not just a binary action.
