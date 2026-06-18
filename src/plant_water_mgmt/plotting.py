"""Figure generation for analysis, experiment reports, and patent evidence.

Three figures, each a standalone function plus a :func:`plot_all` convenience:

* :func:`plot_moisture`   — raw (normalized) moisture vs. the model estimate,
* :func:`plot_confidence` — confidence over time,
* :func:`plot_recovery`   — irrigation events and the recovery phases.

We force the non-interactive ``Agg`` backend so figures render headless (CI,
servers) and only ever get written to disk.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # headless; must precede pyplot import

import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from plant_water_mgmt.schema import RecoveryPhase  # noqa: E402

# Stable colors per recovery phase for shaded bands.
_PHASE_COLORS = {
    RecoveryPhase.STABLE.value: "#e8f0fe",
    RecoveryPhase.TRANSIENT.value: "#fde2e1",
    RecoveryPhase.RECOVERING.value: "#fff3cd",
    RecoveryPhase.SETTLED.value: "#d8f5d8",
    RecoveryPhase.DEGRADED.value: "#f5d0fe",
}


def _irrigation_times(df: pd.DataFrame) -> list:
    return list(df.loc[df["irrigation_event"].astype(bool), "timestamp"])


def _finish(ax, fig, output_path: Path) -> Path:
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    fig.autofmt_xdate()
    fig.tight_layout()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=150)
    plt.close(fig)
    return output_path


def plot_moisture(df: pd.DataFrame, output_path: str | Path) -> Path:
    """Raw normalized moisture vs. the confidence-weighted estimate."""
    output_path = Path(output_path)
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(df["timestamp"], df["normalized_moisture"], label="raw (normalized)",
            color="#9aa0a6", linewidth=1.0, alpha=0.8)
    ax.plot(df["timestamp"], df["estimated_moisture"], label="estimated",
            color="#1a73e8", linewidth=2.0)
    for t in _irrigation_times(df):
        ax.axvline(t, color="#188038", linestyle="--", linewidth=1.0, alpha=0.7)
    ax.set_ylim(-0.02, 1.05)
    ax.set_ylabel("moisture (normalized)")
    ax.set_xlabel("time")
    ax.set_title("Raw vs. estimated soil moisture")
    ax.legend(loc="best")
    return _finish(ax, fig, output_path)


def plot_confidence(df: pd.DataFrame, output_path: str | Path) -> Path:
    """Observation confidence over time, with irrigation markers."""
    output_path = Path(output_path)
    fig, ax = plt.subplots(figsize=(10, 4))
    ax.plot(df["timestamp"], df["confidence"], color="#9334e6", linewidth=1.5)
    ax.fill_between(df["timestamp"], df["confidence"], color="#9334e6", alpha=0.12)
    for t in _irrigation_times(df):
        ax.axvline(t, color="#188038", linestyle="--", linewidth=1.0, alpha=0.7)
    ax.set_ylim(-0.02, 1.05)
    ax.set_ylabel("confidence")
    ax.set_xlabel("time")
    ax.set_title("Observation confidence over time")
    return _finish(ax, fig, output_path)


def plot_recovery(df: pd.DataFrame, output_path: str | Path) -> Path:
    """Irrigation events and recovery phases as shaded bands behind the signal."""
    output_path = Path(output_path)
    fig, ax = plt.subplots(figsize=(10, 4))

    # Shade contiguous runs of the same recovery phase.
    timestamps = list(df["timestamp"])
    phases = list(df["recovery_phase"].astype(str))
    start = 0
    for i in range(1, len(phases) + 1):
        if i == len(phases) or phases[i] != phases[start]:
            color = _PHASE_COLORS.get(phases[start], "#ffffff")
            left = timestamps[start]
            right = timestamps[min(i, len(timestamps) - 1)]
            ax.axvspan(left, right, color=color, alpha=0.9, linewidth=0)
            start = i

    ax.plot(df["timestamp"], df["normalized_moisture"], color="#3c4043",
            linewidth=1.2, label="normalized moisture")
    for t in _irrigation_times(df):
        ax.axvline(t, color="#188038", linestyle="--", linewidth=1.2,
                   label="irrigation")
    ax.set_ylim(-0.02, 1.15)
    ax.set_ylabel("moisture (normalized)")
    ax.set_xlabel("time")
    ax.set_title("Irrigation events and recovery phases")

    # De-duplicate legend labels and add phase swatches.
    handles, labels = ax.get_legend_handles_labels()
    seen: dict[str, object] = {}
    for handle, label in zip(handles, labels):
        seen.setdefault(label, handle)
    phase_patches = [
        plt.Rectangle((0, 0), 1, 1, color=color) for color in _PHASE_COLORS.values()
    ]
    ax.legend(
        list(seen.values()) + phase_patches,
        list(seen.keys()) + [f"phase: {p}" for p in _PHASE_COLORS],
        loc="upper right",
        fontsize=8,
    )
    return _finish(ax, fig, output_path)


def plot_all(df: pd.DataFrame, output_dir: str | Path) -> list[Path]:
    """Render all three figures into ``output_dir``; returns the written paths."""
    output_dir = Path(output_dir)
    return [
        plot_moisture(df, output_dir / "moisture_raw_vs_estimated.png"),
        plot_confidence(df, output_dir / "confidence_over_time.png"),
        plot_recovery(df, output_dir / "irrigation_recovery.png"),
    ]
