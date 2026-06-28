"""Pipeline orchestration — wires the modules together for one sensor stream.

``run_pipeline`` is the seam the CLI's ``run`` command and the tests both use.
It owns the per-sample ordering, which is the important architectural decision:

    1. normalize        raw → normalized_moisture
    2. recovery         update phase + adapt wet_baseline (needs the event flag)
    3. confidence       score the observation (needs the recovery phase)
    4. estimate         confidence-weighted update of the moisture state
    5. policy           estimate + confidence + environment -> watering advice

Each stage is a small, independently-tested module; this file only sequences
them and assembles the :class:`ModelRecord`. Stateful components (confidence,
recovery, estimator) are instantiated once per call, so one ``run_pipeline``
invocation == one continuous stream.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from plant_water_mgmt.confidence_model import (
    BaselineConfidenceModel,
    ConfidenceConfig,
    ConfidenceModel,
)
from plant_water_mgmt.irrigation_policy import IrrigationPolicy, PolicyConfig
from plant_water_mgmt.moisture_estimator import EstimatorConfig, MoistureEstimator
from plant_water_mgmt.recovery_calibrator import RecoveryCalibrator, RecoveryConfig
from plant_water_mgmt.schema import ModelRecord, SensorReading
from plant_water_mgmt.sensor_normalizer import NormalizerConfig, SensorNormalizer


@dataclass(slots=True)
class PipelineConfig:
    """Aggregate config; each module keeps its own nested config dataclass."""

    normalizer: NormalizerConfig = field(default_factory=NormalizerConfig)
    confidence: ConfidenceConfig = field(default_factory=ConfidenceConfig)
    recovery: RecoveryConfig = field(default_factory=RecoveryConfig)
    estimator: EstimatorConfig = field(default_factory=EstimatorConfig)
    policy: PolicyConfig = field(default_factory=PolicyConfig)


def run_pipeline(
    readings: Iterable[SensorReading],
    config: PipelineConfig | None = None,
    *,
    confidence_model: ConfidenceModel | None = None,
) -> list[ModelRecord]:
    """Process a stream of readings into :class:`ModelRecord`s.

    ``confidence_model`` can be injected to swap in an alternative
    implementation; by default the interpretable baseline is used.
    """
    cfg = config or PipelineConfig()

    # Own a private copy of the normalizer config: closed-loop recalibration
    # mutates its wet reference per sample, and that must not leak back into the
    # caller's PipelineConfig (which would make a reused config non-reproducible).
    normalizer = SensorNormalizer(replace(cfg.normalizer))
    calibrator = RecoveryCalibrator(
        cfg.recovery, initial_wet_baseline=cfg.normalizer.wet_reference
    )
    confidence = confidence_model or BaselineConfidenceModel(cfg.confidence)
    estimator = MoistureEstimator(cfg.estimator)
    policy = IrrigationPolicy(cfg.policy)

    records: list[ModelRecord] = []
    for reading in readings:
        raw_value = float(getattr(reading, cfg.normalizer.source))
        # Normalize twice on purpose: the estimator wants a clamped [0, 1] value,
        # while the confidence range-check needs the unclamped value so it can
        # see (and distrust) out-of-range overshoot.
        confidence_normalized = normalizer.normalize_value(raw_value, clamp=False)
        normalized = normalizer.normalize_value(raw_value)

        recovery_state = calibrator.observe(
            normalized=normalized,
            raw_value=raw_value,
            irrigation_event=reading.irrigation_event,
        )
        # Closed-loop recalibration: feed the adapted wet baseline back into the
        # normalizer for the next sample through its explicit API.
        normalizer.set_wet_reference(recovery_state.wet_baseline)
        factors = confidence.score(
            reading=reading,
            normalized=confidence_normalized,
            phase=recovery_state.phase,
        )
        confidence_score = factors.score
        estimated = estimator.update(normalized, confidence_score)
        advice = policy.decide(
            estimated_moisture=estimated,
            confidence=confidence_score,
            reading=reading,
            observed_moisture=normalized,
        )

        records.append(
            ModelRecord(
                timestamp=reading.timestamp,
                soil_adc=reading.soil_adc,
                soil_voltage=reading.soil_voltage,
                air_temp_c=reading.air_temp_c,
                air_rh=reading.air_rh,
                lux=reading.lux,
                pressure_hpa=reading.pressure_hpa,
                irrigation_event=reading.irrigation_event,
                water_ml=reading.water_ml,
                normalized_moisture=normalized,
                confidence=confidence_score,
                confidence_range=factors.range_factor,
                confidence_stability=factors.stability_factor,
                confidence_recovery=factors.recovery_factor,
                confidence_environment=factors.environment_factor,
                confidence_missing_data=factors.missing_data_factor,
                estimated_moisture=estimated,
                recovery_phase=recovery_state.phase,
                recovery_samples_since_event=recovery_state.samples_since_event,
                recovery_stability=recovery_state.stability,
                recovery_plateau_raw=recovery_state.plateau_raw,
                recovery_degraded=recovery_state.degraded,
                wet_baseline=recovery_state.wet_baseline,
                dry_baseline=cfg.normalizer.dry_reference,
                watering_score=advice.watering_score,
                watering_decision=advice.decision,
                traditional_watering_score=advice.traditional_watering_score,
                traditional_watering_decision=advice.traditional_decision,
                proposed_watering_score=advice.proposed_watering_score,
                proposed_watering_decision=advice.proposed_decision,
                decision_disagreement=advice.decision_disagreement,
            )
        )

    return records
