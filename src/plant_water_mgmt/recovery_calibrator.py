"""Post-irrigation recovery calibration (v1 simplified state machine).

After an irrigation event the soil-moisture signal spikes, rises, fluctuates,
and finally settles toward a new "wet" plateau. This module tracks where the
signal is in that recovery and, once it judges the curve to be stable, nudges
the ``wet_baseline`` toward the observed plateau. That adapted baseline can feed
back into the normalizer so calibration tracks sensor drift over time.

The state machine is intentionally simple and fully deterministic so it is easy
to unit-test:

    STABLE ──irrigation──▶ TRANSIENT ──N samples──▶ RECOVERING ──stable──▶ SETTLED
       ▲                                      │                               │
       │                                      └──── timeout ─────▶ DEGRADED ──┘
       └──────────────────────── next plain sample ───────────────────────────┘

The genuine asymptote/curve-fit detection is left as a TODO for Codex.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from statistics import pstdev

from plant_water_mgmt.schema import RecoveryPhase


@dataclass(slots=True)
class RecoveryConfig:
    """Tunables for :class:`RecoveryCalibrator`."""

    transient_samples: int = 2        # samples treated as transient spike after an event
    recovery_window: int = 12         # max samples to wait for a stable plateau
    stability_threshold: float = 0.03  # normalized std below which the curve is "stable"
    trend_threshold: float = 0.02      # normalized slope below which the curve is flat enough
    stability_samples: int = 4        # window size used to judge stability
    baseline_smoothing: float = 0.4   # EMA weight when nudging wet_baseline toward the plateau


@dataclass(slots=True)
class RecoveryState:
    """Snapshot returned after each :meth:`RecoveryCalibrator.observe` call."""

    phase: RecoveryPhase
    samples_since_event: int
    wet_baseline: float
    stability: float
    plateau_raw: float
    degraded: bool


class RecoveryCalibrator:
    """Tracks the recovery phase and adapts the wet baseline.

    ``observe`` takes primitives (not a :class:`SensorReading`) on purpose, to
    keep this module decoupled from the raw schema: it only needs the
    normalized value, the raw value (in the same units as ``wet_baseline``), and
    whether an irrigation event occurred on this sample.
    """

    def __init__(
        self,
        config: RecoveryConfig | None = None,
        *,
        initial_wet_baseline: float,
    ) -> None:
        self.config = config or RecoveryConfig()
        self.phase: RecoveryPhase = RecoveryPhase.STABLE
        self.samples_since_event: int = 0
        self.wet_baseline: float = float(initial_wet_baseline)
        self._last_stability: float = 0.0
        self._last_plateau_raw: float = float(initial_wet_baseline)
        self._degraded: bool = False
        # Buffers fill only during RECOVERING (transient spike is excluded).
        k = self.config.stability_samples
        self._norm_buf: deque[float] = deque(maxlen=k)
        self._raw_buf: deque[float] = deque(maxlen=k)

    def observe(
        self,
        *,
        normalized: float,
        raw_value: float,
        irrigation_event: bool,
    ) -> RecoveryState:
        """Advance the state machine by one sample and return the new state."""
        if irrigation_event:
            self.phase = RecoveryPhase.TRANSIENT
            self.samples_since_event = 0
            self._last_stability = 0.0
            self._last_plateau_raw = self.wet_baseline
            self._degraded = False
            self._norm_buf.clear()
            self._raw_buf.clear()
            return self._state()

        if self.phase in (RecoveryPhase.STABLE, RecoveryPhase.SETTLED, RecoveryPhase.DEGRADED):
            # Terminal recovery states collapse back to STABLE on the next
            # ordinary sample; their one-sample label remains visible in output.
            self.phase = RecoveryPhase.STABLE
            self._degraded = False
            return self._state()

        # We are mid-recovery: TRANSIENT or RECOVERING.
        self.samples_since_event += 1

        if self.phase is RecoveryPhase.TRANSIENT:
            if self.samples_since_event >= self.config.transient_samples:
                self.phase = RecoveryPhase.RECOVERING
                self._push(normalized, raw_value)  # first real recovery sample
            return self._state()

        # RECOVERING
        self._push(normalized, raw_value)
        if self._is_stable():
            self._settle()
        elif self.samples_since_event > self.config.recovery_window:
            # Timed out waiting for a clean plateau; do not update calibration.
            self._mark_degraded()
        return self._state()

    # --- helpers ------------------------------------------------------------

    def _push(self, normalized: float, raw_value: float) -> None:
        if math.isfinite(float(normalized)):
            self._norm_buf.append(normalized)
        if math.isfinite(float(raw_value)):
            self._raw_buf.append(raw_value)
        self._last_stability = self._window_std()
        self._last_plateau_raw = self._plateau_raw()

    def _is_stable(self) -> bool:
        if len(self._norm_buf) < self.config.stability_samples:
            return False
        return (
            self._window_std() <= self.config.stability_threshold
            and abs(self._window_slope()) <= self.config.trend_threshold
        )

    def _settle(self) -> None:
        """Confirm settle and nudge ``wet_baseline`` toward the observed plateau."""
        if self._raw_buf:
            plateau = self._plateau_raw()
            s = self.config.baseline_smoothing
            self.wet_baseline = (1.0 - s) * self.wet_baseline + s * plateau
            self._last_plateau_raw = plateau
        self._degraded = False
        self.phase = RecoveryPhase.SETTLED

    def _mark_degraded(self) -> None:
        self._last_plateau_raw = self._plateau_raw()
        self._degraded = True
        self.phase = RecoveryPhase.DEGRADED

    def _window_std(self) -> float:
        if len(self._norm_buf) < 2:
            return 0.0
        return pstdev(self._norm_buf)

    def _window_slope(self) -> float:
        if len(self._norm_buf) < 2:
            return 0.0
        return (self._norm_buf[-1] - self._norm_buf[0]) / (len(self._norm_buf) - 1)

    def _plateau_raw(self) -> float:
        if not self._raw_buf:
            return self.wet_baseline
        return sum(self._raw_buf) / len(self._raw_buf)

    def _state(self) -> RecoveryState:
        return RecoveryState(
            phase=self.phase,
            samples_since_event=self.samples_since_event,
            wet_baseline=self.wet_baseline,
            stability=self._last_stability,
            plateau_raw=self._last_plateau_raw,
            degraded=self._degraded,
        )


# TODO(codex): replace the heuristic state machine with the full patent calibration.
#   - fit the recovery curve (e.g. exponential approach) and detect the
#     asymptote instead of thresholding a rolling std,
#   - distinguish a genuine new wet baseline from sensor noise / partial wetting,
#   - account for water_ml volume and soil type when judging the expected rise.
