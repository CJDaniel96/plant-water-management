"""Unit tests for the recovery-phase state machine and baseline adaptation."""

from __future__ import annotations

from plant_water_mgmt.recovery_calibrator import RecoveryCalibrator, RecoveryConfig
from plant_water_mgmt.schema import RecoveryPhase


def test_irrigation_event_enters_transient() -> None:
    cal = RecoveryCalibrator(initial_wet_baseline=2.0)
    state = cal.observe(normalized=0.4, raw_value=2.4, irrigation_event=True)
    assert state.phase is RecoveryPhase.TRANSIENT
    assert state.samples_since_event == 0


def test_recovery_phase_follows_transient_period() -> None:
    cal = RecoveryCalibrator(
        RecoveryConfig(transient_samples=1, stability_samples=4),
        initial_wet_baseline=2.0,
    )
    cal.observe(normalized=0.4, raw_value=2.4, irrigation_event=True)
    state = cal.observe(normalized=0.6, raw_value=1.8, irrigation_event=False)
    assert state.phase is RecoveryPhase.RECOVERING
    assert state.samples_since_event == 1


def test_plain_stream_stays_stable() -> None:
    cal = RecoveryCalibrator(initial_wet_baseline=2.0)
    for _ in range(5):
        state = cal.observe(normalized=0.5, raw_value=2.1, irrigation_event=False)
        assert state.phase is RecoveryPhase.STABLE


def test_full_recovery_progression_and_baseline_update() -> None:
    cal = RecoveryCalibrator(
        RecoveryConfig(transient_samples=2, stability_samples=4,
                       stability_threshold=0.03, baseline_smoothing=0.4),
        initial_wet_baseline=2.0,
    )
    # (normalized, raw) following a realistic rise → settle after irrigation.
    stream = [
        (0.40, 2.40, True),   # irrigation event
        (0.50, 2.20, False),  # transient
        (0.70, 1.70, False),  # → recovering
        (0.85, 1.40, False),
        (0.90, 1.28, False),
        (0.90, 1.26, False),
        (0.90, 1.24, False),  # → settled (curve is flat)
    ]
    phases = []
    for normalized, raw, event in stream:
        state = cal.observe(normalized=normalized, raw_value=raw, irrigation_event=event)
        phases.append(state.phase)

    assert RecoveryPhase.TRANSIENT in phases
    assert RecoveryPhase.RECOVERING in phases
    assert RecoveryPhase.SETTLED in phases
    # Baseline was nudged from 2.0 toward the observed wet plateau (~1.3).
    assert 1.2 < cal.wet_baseline < 2.0

    # After settling, an ordinary sample returns to STABLE.
    state = cal.observe(normalized=0.89, raw_value=1.25, irrigation_event=False)
    assert state.phase is RecoveryPhase.STABLE


def test_recovery_times_out_into_degraded_without_updating_baseline() -> None:
    cal = RecoveryCalibrator(
        RecoveryConfig(transient_samples=1, recovery_window=4, stability_threshold=0.0),
        initial_wet_baseline=2.0,
    )
    cal.observe(normalized=0.4, raw_value=2.4, irrigation_event=True)
    # Feed a never-stable (noisy) signal; it must eventually give up and settle.
    phases = []
    for i in range(10):
        noisy = 0.5 + (0.1 if i % 2 else -0.1)
        state = cal.observe(normalized=noisy, raw_value=1.5, irrigation_event=False)
        phases.append(state.phase)
    assert RecoveryPhase.DEGRADED in phases
    assert cal.wet_baseline == 2.0
