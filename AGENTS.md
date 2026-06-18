# AGENTS.md

Canonical, tool-agnostic guide for AI agents (Codex, Claude Code, others)
working in this repo. Read this before changing code. `CLAUDE.md` defers to this
file for the shared rules.

## What this project is

A Phase-1 **software skeleton** for a patent prototype: confidence-weighted soil
moisture estimation with post-irrigation recovery calibration. The structure,
tests, and data contracts are in place; the **core algorithms are intentionally
simple baselines** awaiting the real patent method. Start at
[`README.md`](README.md) and [`docs/architecture.md`](docs/architecture.md).

## Golden rules

1. **Do not over-implement the patent algorithm yet** unless explicitly asked.
   Respect the v1/baseline boundary; deepen one module at a time.
2. **One responsibility per module.** Never collapse logic into a single file.
   New cross-cutting logic gets its own module + config + tests.
3. **Keep the repo green.** After any change, `uv run pytest` must pass and the
   `simulate → run → plot` CLI must still work. Add/extend tests with code.
4. **Preserve the CSV contract.** `RAW_COLUMNS` / `MODEL_COLUMNS` in
   `schema.py` are the source of truth and the firmware/simulator interface.
   Change them only deliberately, and update `data_io`, docs, and tests together.
5. **Firmware stays a placeholder.** Do not make `firmware/` the center of the
   project.
6. **Leave the trail.** When you implement a `TODO(codex)`, remove/replace it
   and update the relevant doc.

## Conventions

- **Python 3.11+**, managed with `uv`. Dependencies: `numpy`, `pandas`,
  `matplotlib`; dev: `pytest`. No web framework, no database, no large
  frameworks. Don't add dependencies without good reason.
- **Data structures are stdlib `@dataclass`** (we chose dataclasses over
  pydantic for simplicity). Input validation lives in `data_io`, not in the
  dataclasses.
- **Type hints everywhere**; `from __future__ import annotations` at the top of
  each module.
- **Each module owns a `*Config` dataclass** with defaults; `PipelineConfig`
  aggregates them. Modules must not import each other's configs.
- **Low coupling.** Modules communicate via plain values. Note that
  `recovery_calibrator` and `moisture_estimator` deliberately take primitives
  (not `SensorReading`) to stay decoupled from the schema.
- **Stateful components** (`confidence_model`, `recovery_calibrator`,
  `moisture_estimator`) are instantiated once per stream inside `run_pipeline`.
- **Determinism.** Anything random flows through a seed (`SimulatorConfig.seed`
  → `numpy.random.default_rng`). Keep tests hardware-free and deterministic.
- Module docstrings explain *why*; keep comment density consistent with the
  existing files.

## Commands

```bash
uv sync                                   # install deps (+ dev)
uv run pytest                             # all tests
uv run pytest tests/test_pipeline.py -q   # one module
uv run python -m plant_water_mgmt simulate --output data/simulation/demo.csv
uv run python -m plant_water_mgmt run --input data/simulation/demo.csv --output outputs/model_output.csv
uv run python -m plant_water_mgmt plot --input outputs/model_output.csv --output outputs/figures/
grep -rn "TODO(codex)" src/               # the core-algorithm worklist
```

## Core-algorithm hand-off map

Where the real patent method replaces the baselines (full notes inline at each
`TODO(codex)`):

| Module | Baseline now | To implement |
|---|---|---|
| `sensor_normalizer.py` | linear min-max | temp/humidity compensation, per-soil transfer curve, accept adapted `wet_reference` |
| `confidence_model.py` | product of 5 heuristic/debug factors | learned/Bayesian weighting, sensor-fusion cross-checks, calibrated probabilities |
| `recovery_calibrator.py` | rolling-std/slope settle detection with degraded timeout | curve fit / asymptote detection, drift-aware baseline, use `water_ml`/soil type |
| `moisture_estimator.py` | confidence-weighted EMA with missing-data hold | adaptive `α`, Kalman/noise model, track uncertainty |
| `irrigation_policy.py` | confidence-aware rules + threshold comparison/cooldown | cost-aware optimization, forecast timing, recommend `water_ml` |
| `simulator.py` | single-event variable-water scenario | multi-event, soil-type curves, weather, **ground-truth column** |

## Definition of done (per change)

- [ ] `uv run pytest` passes; new behavior is tested.
- [ ] `simulate → run → plot` still runs clean.
- [ ] CSV contract intact (or changed in lockstep across `schema`, `data_io`,
      docs, tests).
- [ ] Touched `TODO(codex)` markers and docs updated.
- [ ] Type hints present; module boundaries respected.
