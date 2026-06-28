"""Command-line interface: ``simulate``, ``run``, ``plot``.

Thin argparse wiring on top of the library. Each subcommand maps to one handler
that orchestrates the relevant modules and prints a short, scriptable summary.

Examples
--------
    python -m plant_water_mgmt simulate --output data/simulation/demo.csv
    python -m plant_water_mgmt run --input data/simulation/demo.csv \
        --output outputs/model_output.csv
    python -m plant_water_mgmt plot --input outputs/model_output.csv \
        --output outputs/figures/
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from plant_water_mgmt import __version__


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="plant_water_mgmt",
        description="Confidence-weighted plant water management (patent prototype).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    # --- simulate ---
    p_sim = sub.add_parser("simulate", help="Generate a synthetic sensor stream CSV.")
    p_sim.add_argument("--output", "-o", required=True, type=Path,
                       help="Destination CSV path.")
    p_sim.add_argument("--steps", type=int, default=None, help="Number of samples.")
    p_sim.add_argument("--seed", type=int, default=None, help="RNG seed.")
    p_sim.add_argument("--missing-rate", type=float, default=None,
                       help="Probability each sample is dropped (0..1).")
    p_sim.add_argument("--missing-value-rate", type=float, default=None,
                       help="Probability a present row has a NaN soil reading (0..1).")
    p_sim.set_defaults(func=_cmd_simulate)

    # --- run ---
    p_run = sub.add_parser("run", help="Run the model over a sensor CSV.")
    p_run.add_argument("--input", "-i", required=True, type=Path,
                       help="Input sensor CSV.")
    p_run.add_argument("--output", "-o", required=True, type=Path,
                       help="Destination processed CSV.")
    p_run.set_defaults(func=_cmd_run)

    # --- plot ---
    p_plot = sub.add_parser("plot", help="Render figures from processed output.")
    p_plot.add_argument("--input", "-i", required=True, type=Path,
                        help="Processed model CSV.")
    p_plot.add_argument("--output", "-o", required=True, type=Path,
                        help="Output directory for figures.")
    p_plot.set_defaults(func=_cmd_plot)

    return parser


def _cmd_simulate(args: argparse.Namespace) -> int:
    # Imported lazily so `--help` stays fast and import errors are localized.
    from plant_water_mgmt.data_io import write_readings
    from plant_water_mgmt.simulator import SimulatorConfig, generate_readings

    overrides = {}
    if args.steps is not None:
        overrides["steps"] = args.steps
    if args.seed is not None:
        overrides["seed"] = args.seed
    if args.missing_rate is not None:
        overrides["missing_rate"] = args.missing_rate
    if args.missing_value_rate is not None:
        overrides["missing_value_rate"] = args.missing_value_rate

    config = SimulatorConfig(**overrides)
    readings = generate_readings(config)
    path = write_readings(readings, args.output)
    print(f"simulate: wrote {len(readings)} readings → {path}")
    return 0


def _cmd_run(args: argparse.Namespace) -> int:
    from plant_water_mgmt.data_io import read_readings, write_records
    from plant_water_mgmt.pipeline import run_pipeline

    readings = read_readings(args.input)
    records = run_pipeline(readings)
    path = write_records(records, args.output)
    print(f"run: processed {len(records)} records → {path}")
    return 0


def _cmd_plot(args: argparse.Namespace) -> int:
    from plant_water_mgmt.data_io import read_records_df
    from plant_water_mgmt.plotting import plot_all

    df = read_records_df(args.input)
    paths = plot_all(df, args.output)
    print(f"plot: wrote {len(paths)} figures → {args.output}")
    for p in paths:
        print(f"  - {p}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Entry point for ``python -m plant_water_mgmt`` and the console script."""
    parser = _build_parser()
    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
