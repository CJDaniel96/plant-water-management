# CLAUDE.md

Guidance for Claude Code in this repo. **The shared, canonical rules live in
[`AGENTS.md`](AGENTS.md) — read that first.** This file adds Claude-specific
notes and a fast orientation; it does not duplicate the full convention list.

## 30-second orientation

Phase-1 **software skeleton** for a patent prototype: confidence-weighted soil
moisture estimation + post-irrigation recovery calibration. Core modules are
**simple baselines** with `TODO(codex)` markers; firmware is a placeholder.

- Architecture & module map → [`docs/architecture.md`](docs/architecture.md)
- Per-sample data flow & schema → [`docs/data_flow.md`](docs/data_flow.md)
- Validation roadmap → [`docs/experiment_plan.md`](docs/experiment_plan.md)
- The per-sample pipeline order is the heart of it:
  `normalize → recovery → confidence → estimate → policy`
  (`src/plant_water_mgmt/pipeline.py`).

## Commands (uv project)

```bash
uv run pytest                  # MUST pass after every change
uv run python -m plant_water_mgmt simulate --output data/simulation/demo.csv
uv run python -m plant_water_mgmt run --input data/simulation/demo.csv --output outputs/model_output.csv
uv run python -m plant_water_mgmt plot --input outputs/model_output.csv --output outputs/figures/
```

Always invoke Python via `uv run` so the project venv is used. The package lives
under `src/` (src-layout); tests import it as `plant_water_mgmt`.

## The few things most likely to trip you up

- **Don't over-build the patent algorithm.** This phase is the skeleton. Deepen
  one module's `TODO(codex)` at a time, only when asked. The worklist:
  `grep -rn "TODO(codex)" src/`.
- **Keep modules decoupled and one-responsibility.** Don't merge logic into a
  single file. `recovery_calibrator` and `moisture_estimator` take primitives,
  not `SensorReading`, on purpose — preserve that.
- **CSV contract is law.** `RAW_COLUMNS` / `MODEL_COLUMNS` in `schema.py` are the
  firmware/simulator/pipeline interface. If you change them, update `data_io`,
  the docs, and the tests in the same change.
- **Data structures are stdlib dataclasses** (not pydantic) by deliberate
  choice; validation belongs in `data_io`.
- **Keep it green & verify for real.** After changes, run `uv run pytest` *and*
  the `simulate → run → plot` smoke test before declaring done. Reading back a
  generated figure is a good final check.
- **Firmware is a placeholder** — not the project's focus.

## Definition of done

See the checklist in [`AGENTS.md`](AGENTS.md#definition-of-done-per-change).
Short version: tests pass, CLI runs, CSV contract intact, `TODO`s and docs
updated, type hints present.
