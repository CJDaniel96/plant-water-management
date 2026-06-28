"""Synthetic sensor-stream generator (baseline).

Produces a physically plausible soil-moisture story so the rest of the pipeline
can be exercised without hardware:

    dry decline → irrigation event → rapid rise → fluctuation → settle → slow decline

On top of the "true" curve it can layer:

* ``noise``               — per-sample Gaussian measurement noise,
* ``drift``               — slow cumulative sensor bias,
* ``transient_spike``     — a brief over-wet spike at the irrigation moment
                            (water pooling on the probe), and
* ``missing_rate``        — randomly dropped samples (an ESP32 dropout), which
                            appear downstream as gaps in the timestamps, and
* ``missing_value_rate``  — present rows whose soil reading is NaN (the sensor
                            failed but the row was still emitted), which exercise
                            the pipeline's missing-value handling.

The "true" moisture is built in normalized [0, 1] space and then mapped back to
raw volts / ADC counts using the same dry/wet references the normalizer uses, so
the round-trip is self-consistent. Output is a list of typed
:class:`SensorReading`; :mod:`plant_water_mgmt.data_io` handles CSV writing.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np

from plant_water_mgmt.schema import MISSING_ADC, SensorReading

_SECONDS_PER_DAY = 86_400.0


@dataclass(slots=True)
class SimulatorConfig:
    """Knobs for :func:`generate_readings`."""

    steps: int = 240                 # number of samples (before any dropouts)
    sample_interval_s: int = 60      # seconds between samples
    start_time: datetime | None = None  # defaults to 2026-01-01T00:00:00
    seed: int | None = 42            # RNG seed; None → nondeterministic

    # --- moisture trajectory (normalized [0, 1]) ---
    start_moisture: float = 0.55
    dry_decline_per_step: float = 0.004    # pre-irrigation drying rate
    irrigation_step: int = 80              # sample index where water is applied
    water_ml: float = 200.0
    reference_water_ml: float = 200.0       # water volume that reaches the configured target
    rise_steps: int = 8                    # samples of rapid rise after irrigation
    post_irrigation_target: float = 0.92   # plateau the soil rises toward
    max_moisture: float = 0.98             # cap for large water volumes
    rise_rate: float = 0.55                # exponential approach factor toward target
    fluctuation_steps: int = 20            # samples of fluctuation around the plateau
    fluctuation_amp: float = 0.02          # amplitude of that fluctuation
    slow_decline_per_step: float = 0.0025  # post-recovery drying rate

    # --- imperfections ---
    noise_std: float = 0.01          # Gaussian noise in normalized units
    drift_per_step: float = 0.0      # cumulative normalized drift per step
    transient_spike: float = 0.12    # extra normalized moisture at the event, decaying
    missing_rate: float = 0.0        # probability each sample is dropped from the output
    missing_value_rate: float = 0.0  # probability a present row has a NaN soil reading

    # --- raw mapping / environment ---
    dry_reference: float = 3.0       # volts at fully dry (mirror of NormalizerConfig)
    wet_reference: float = 1.2       # volts saturated
    adc_max: int = 4095
    adc_vref: float = 3.3
    base_temp_c: float = 25.0
    temp_amplitude_c: float = 5.0
    base_rh: float = 55.0
    base_pressure_hpa: float = 1013.0
    max_lux: float = 30000.0


def _true_trajectory(cfg: SimulatorConfig) -> np.ndarray:
    """Build the noise-free normalized moisture curve across all phases."""
    moisture = np.empty(cfg.steps, dtype=float)
    rise_end = cfg.irrigation_step + cfg.rise_steps
    fluct_end = rise_end + cfg.fluctuation_steps

    current = cfg.start_moisture
    recovery_target: float | None = None
    for t in range(cfg.steps):
        if t < cfg.irrigation_step:
            current -= cfg.dry_decline_per_step                      # dry decline
        elif t <= rise_end:
            if recovery_target is None:
                recovery_target = _post_irrigation_target(current, cfg)
            current += (recovery_target - current) * cfg.rise_rate    # rapid rise
        elif t <= fluct_end:
            # Fluctuation around the plateau (deterministic part; noise added later).
            phase = 2.0 * math.pi * (t - rise_end) / max(1, cfg.fluctuation_steps)
            target = recovery_target or cfg.post_irrigation_target
            current = target + cfg.fluctuation_amp * math.sin(phase)
        else:
            current -= cfg.slow_decline_per_step                     # slow decline
        moisture[t] = current

    # Transient over-wet spike right at/after the irrigation moment.
    if cfg.transient_spike > 0:
        spike_scale = max(0.0, cfg.water_ml) / max(cfg.reference_water_ml, 1e-9)
        spike_scale = min(1.5, spike_scale)
        for offset in range(cfg.rise_steps + 1):
            idx = cfg.irrigation_step + offset
            if idx >= cfg.steps:
                break
            moisture[idx] += cfg.transient_spike * spike_scale * math.exp(-offset)

    return moisture


def _post_irrigation_target(current: float, cfg: SimulatorConfig) -> float:
    """Map irrigation volume to a deterministic wet target."""
    if cfg.water_ml <= 0:
        return current
    response = max(0.0, cfg.water_ml) / max(cfg.reference_water_ml, 1e-9)
    base_response = min(1.0, response)
    target = current + (cfg.post_irrigation_target - current) * base_response
    if response > 1.0:
        extra_response = min(1.0, response - 1.0)
        target += (cfg.max_moisture - target) * extra_response
    return min(cfg.max_moisture, max(0.0, target))


def _to_adc(voltage: float, cfg: SimulatorConfig) -> int:
    counts = round(voltage / cfg.adc_vref * cfg.adc_max)
    return int(min(cfg.adc_max, max(0, counts)))


def generate_readings(config: SimulatorConfig | None = None) -> list[SensorReading]:
    """Generate a synthetic stream of :class:`SensorReading` objects."""
    cfg = config or SimulatorConfig()
    rng = np.random.default_rng(cfg.seed)
    start_time = cfg.start_time or datetime(2026, 1, 1, 0, 0, 0)

    true_moisture = _true_trajectory(cfg)
    noise = rng.normal(0.0, cfg.noise_std, size=cfg.steps)
    drift = np.arange(cfg.steps) * cfg.drift_per_step
    observed = np.clip(true_moisture + noise + drift, 0.0, 1.0)

    span = cfg.dry_reference - cfg.wet_reference
    drop_mask = rng.random(cfg.steps) < cfg.missing_rate
    # Draw the NaN mask only when needed so existing seeds stay byte-reproducible.
    nan_mask = (
        rng.random(cfg.steps) < cfg.missing_value_rate
        if cfg.missing_value_rate > 0.0
        else None
    )

    readings: list[SensorReading] = []
    for t in range(cfg.steps):
        if drop_mask[t]:
            continue  # simulated dropout → gap in the timestamps

        moisture = float(observed[t])
        voltage = cfg.dry_reference - moisture * span
        adc = _to_adc(voltage, cfg)
        # Keep voltage consistent with the quantized ADC value.
        voltage = adc / cfg.adc_max * cfg.adc_vref

        timestamp = start_time + timedelta(seconds=t * cfg.sample_interval_s)
        env = _environment(t, moisture, cfg, rng)
        is_event = t == cfg.irrigation_step

        if nan_mask is not None and nan_mask[t] and not is_event:
            # Sensor read failed but the row was still emitted: NaN soil value.
            voltage = float("nan")
            adc = MISSING_ADC

        readings.append(
            SensorReading(
                timestamp=timestamp,
                soil_adc=adc,
                soil_voltage=round(voltage, 4),
                air_temp_c=env["temp"],
                air_rh=env["rh"],
                lux=env["lux"],
                pressure_hpa=env["pressure"],
                irrigation_event=is_event,
                water_ml=cfg.water_ml if is_event else 0.0,
            )
        )

    return readings


def _environment(
    t: int,
    moisture: float,
    cfg: SimulatorConfig,
    rng: np.random.Generator,
) -> dict[str, float]:
    """Plausible (not physically exact) auxiliary-sensor values for sample ``t``."""
    theta = 2.0 * math.pi * (t * cfg.sample_interval_s) / _SECONDS_PER_DAY
    temp = cfg.base_temp_c + cfg.temp_amplitude_c * math.sin(theta - math.pi / 2)
    temp += float(rng.normal(0.0, 0.2))
    lux = max(0.0, cfg.max_lux * math.sin(theta)) + float(rng.normal(0.0, 50.0))
    lux = max(0.0, lux)
    # Humidity falls with temperature but rises with soil moisture (local effect).
    rh = cfg.base_rh - 0.6 * (temp - cfg.base_temp_c) + 15.0 * moisture
    rh = min(100.0, max(0.0, rh + float(rng.normal(0.0, 0.5))))
    pressure = cfg.base_pressure_hpa + 2.0 * math.sin(theta) + float(rng.normal(0.0, 0.1))
    return {
        "temp": round(temp, 2),
        "rh": round(rh, 2),
        "lux": round(lux, 1),
        "pressure": round(pressure, 2),
    }


# TODO(codex): richer simulation for stronger experiments / patent figures.
#   - multiple irrigation events with independent water_ml values,
#   - soil-type-dependent drying curves and non-linear sensor transfer,
#   - correlated environmental weather patterns (multi-day),
#   - labelled "ground-truth" moisture column for quantitative error metrics.
