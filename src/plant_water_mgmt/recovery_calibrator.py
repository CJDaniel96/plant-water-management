"""Post-irrigation recovery calibration (v1 simplified state machine).

After an irrigation event the soil-moisture signal spikes, rises, fluctuates,
and finally settles toward a new "wet" plateau. This module tracks where the
signal is in that recovery and, once it judges the curve to be stable, nudges
the ``wet_baseline`` toward the observed plateau. That adapted baseline can feed
back into the normalizer so calibration tracks sensor drift over time.

The state machine is intentionally simple and fully deterministic so it is easy
to unit-test:

    STABLE ──irrigation──▶ TRANSIENT ──N samples──▶ RECOVERING ──stable──▶ SETTLED
       ▲                                                                      │
       └──────────────────────── next plain sample ───────────────────────────┘

The genuine asymptote/curve-fit detection is left as a TODO for Codex.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from statistics import pstdev

from plant_water_mgmt.schema import RecoveryPhase


@dataclass(slots=True)
class RecoveryConfig:
    """Tunables for :class:`RecoveryCalibrator`."""

    transient_samples: int = 2        # samples treated as transient spike after an event
    recovery_window: int = 12         # give up waiting for "stable" after this many samples
    stability_threshold: float = 0.03  # normalized std below which the curve is "stable"
    stability_samples: int = 4        # window size used to judge stability
    baseline_smoothing: float = 0.4   # EMA weight when nudging wet_baseline toward the plateau


@dataclass(slots=True)
class RecoveryState:
    """Snapshot returned after each :meth:`RecoveryCalibrator.observe` call."""

    phase: RecoveryPhase
    samples_since_event: int
    wet_baseline: float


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
            self._norm_buf.clear()
            self._raw_buf.clear()
            return self._state()

        if self.phase in (RecoveryPhase.STABLE, RecoveryPhase.SETTLED):
            # SETTLED collapses back to STABLE on the next ordinary sample.
            self.phase = RecoveryPhase.STABLE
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
            # Timed out waiting for a clean plateau; accept what we have.
            self._settle()
        return self._state()

    # --- helpers ------------------------------------------------------------

    def _push(self, normalized: float, raw_value: float) -> None:
        self._norm_buf.append(normalized)
        self._raw_buf.append(raw_value)

    def _is_stable(self) -> bool:
        if len(self._norm_buf) < self.config.stability_samples:
            return False
        return pstdev(self._norm_buf) <= self.config.stability_threshold

    def _settle(self) -> None:
        """Confirm settle and nudge ``wet_baseline`` toward the observed plateau."""
        if self._raw_buf:
            plateau = sum(self._raw_buf) / len(self._raw_buf)
            s = self.config.baseline_smoothing
            self.wet_baseline = (1.0 - s) * self.wet_baseline + s * plateau
        self.phase = RecoveryPhase.SETTLED

    def _state(self) -> RecoveryState:
        return RecoveryState(
            phase=self.phase,
            samples_since_event=self.samples_since_event,
            wet_baseline=self.wet_baseline,
        )


# TODO(codex): replace the heuristic state machine with the patent calibration.
#   - fit the recovery curve (e.g. exponential approach) and detect the
#     asymptote instead of thresholding a rolling std,
#   - distinguish a genuine new wet baseline from sensor noise / partial wetting,
#   - feed the adapted wet_baseline back into NormalizerConfig.wet_reference,
#   - account for water_ml volume and soil type when judging the expected rise.
