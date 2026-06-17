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

from plant_water_mgmt.schema import SensorReading, WateringDecision


def _clamp01(x: float) -> float:
    return min(1.0, max(0.0, x))


@dataclass(slots=True)
class PolicyConfig:
    """Tunables for :class:`IrrigationPolicy`."""

    dry_threshold: float = 0.35       # below this estimated moisture, consider watering
    critical_threshold: float = 0.20  # below this, irrigate even at modest score
    min_confidence: float = 0.40      # below this, never act — only MONITOR
    irrigate_score: float = 0.50      # score at/above which we irrigate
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


class IrrigationPolicy:
    """Stateless rule-based watering policy."""

    def __init__(self, config: PolicyConfig | None = None) -> None:
        self.config = config or PolicyConfig()

    def decide(
        self,
        *,
        estimated_moisture: float,
        confidence: float,
        reading: SensorReading,
    ) -> IrrigationAdvice:
        score = self._watering_score(estimated_moisture, reading)
        decision = self._decision(estimated_moisture, confidence, score)
        return IrrigationAdvice(watering_score=score, decision=decision)

    # --- pieces -------------------------------------------------------------

    def _watering_score(self, estimated_moisture: float, reading: SensorReading) -> float:
        cfg = self.config
        if cfg.dry_threshold <= 0:
            return 0.0
        # Deficit: 0 when at/above the dry threshold, 1 when bone dry.
        deficit = _clamp01((cfg.dry_threshold - estimated_moisture) / cfg.dry_threshold)
        modifier = 1.0
        if reading.lux > cfg.high_lux:
            modifier += cfg.high_lux_bonus
        if reading.air_temp_c > cfg.high_temp_c:
            modifier += cfg.high_temp_bonus
        return _clamp01(deficit * modifier)

    def _decision(
        self,
        estimated_moisture: float,
        confidence: float,
        score: float,
    ) -> WateringDecision:
        cfg = self.config
        if confidence < cfg.min_confidence:
            # Untrustworthy estimate — do not act on it.
            return WateringDecision.MONITOR
        if estimated_moisture <= cfg.critical_threshold:
            return WateringDecision.IRRIGATE
        if score >= cfg.irrigate_score:
            return WateringDecision.IRRIGATE
        return WateringDecision.HOLD


# TODO(codex): replace the rule baseline with the patent decision method.
#   - cost-aware optimization (water budget, plant water-stress model),
#   - forecast-driven timing (don't irrigate right before expected rain / dusk),
#   - hysteresis / minimum interval between irrigations to avoid oscillation,
#   - couple watering volume (water_ml) recommendation, not just a binary action.
