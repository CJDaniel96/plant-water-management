# Plant Water Management

Software prototype for the patent:
**"A plant water management method, system and electronic device based on
observation-confidence weighting and post-irrigation recovery calibration."**

The system ingests a soil/environment sensor stream and produces a
**confidence-weighted moisture estimate** plus a **watering recommendation**.
Two ideas are central:

1. **Observation-confidence weighting** — every reading gets a trust score, and
   the state estimate updates *proportionally to that trust*, so noise,
   transients, and bad readings are downweighted automatically.
2. **Post-irrigation recovery calibration** — after watering, the system tracks
   the recovery curve, detects when it settles, and adapts the wet baseline.

> **Phase 1 (this repo): a clean, testable, extensible skeleton.** The core
> modules ship simple, working baselines with clear `TODO(codex)` markers where
> the full patent algorithm will go. Firmware is a placeholder.

## Hardware (target)

- ESP-WROOM-32 DevKit V1
- DFRobot Gravity capacitive soil moisture sensor (analog)
- CJMCU HTU21D + BMP180 + BH1750FVI (I²C: air temp/RH, pressure, lux)
- Breadboard + jumper wires

No hardware is needed to run this repo — the simulator generates the same data.

## Quickstart

Requires Python 3.11+ and [`uv`](https://docs.astral.sh/uv/).

```bash
uv sync                 # create the venv and install deps (+ dev tools)
uv run pytest           # run the test suite (48 tests)
```

Run the three-stage workflow:

```bash
# 1. generate a synthetic sensor stream
uv run python -m plant_water_mgmt simulate --output data/simulation/demo.csv

# 2. run the model over it → processed CSV
uv run python -m plant_water_mgmt run \
    --input data/simulation/demo.csv --output outputs/model_output.csv

# 3. render the three figures
uv run python -m plant_water_mgmt plot \
    --input outputs/model_output.csv --output outputs/figures/
```

`simulate` accepts `--steps`, `--seed`, and `--missing-rate`. After
`uv sync` the console script `plant-water-mgmt` is also available (drop the
`python -m`).

## What you get

`outputs/model_output.csv` has the 9 raw fields plus derived/debug columns:
normalized moisture, decomposed confidence factors, confidence-weighted
estimated moisture, recovery calibration diagnostics, and traditional-vs-
proposed watering decision comparison. The `plot` step writes:

- `moisture_raw_vs_estimated.png` — raw vs. confidence-weighted estimate
- `confidence_over_time.png` — the confidence trace
- `irrigation_recovery.png` — recovery-phase bands + irrigation markers

These are built to drop into experiment reports and patent exhibits.

## Project structure

```
src/plant_water_mgmt/   # the package — one file per responsibility
  schema.py             # dataclasses + canonical CSV columns
  sensor_normalizer.py  # raw → normalized moisture (min-max)
  confidence_model.py   # observation trust score  ← patent core
  recovery_calibrator.py# post-irrigation phase machine + baseline  ← patent core
  moisture_estimator.py # confidence-weighted update
  irrigation_policy.py  # watering score & decision (rule baseline)
  simulator.py          # synthetic data generator
  data_io.py            # CSV read/write + validation
  plotting.py           # the three figures
  pipeline.py           # orchestration
  cli.py / __main__.py  # simulate / run / plot
tests/                  # one test module per core module
docs/                   # architecture, data flow, experiment plan
firmware/esp32/         # PLACEHOLDER firmware
data/  outputs/         # generated artifacts (gitignored; dirs kept)
```

## Module responsibilities

| Module | Responsibility |
|---|---|
| `sensor_normalizer` | Map raw ADC/voltage to `normalized_moisture` ∈ [0,1] via min-max calibration. |
| `confidence_model` | Score each observation's trustworthiness from range, short-term stability, recovery phase, environment, and missing-data/timestamp gaps. |
| `recovery_calibrator` | Track the post-irrigation recovery phase; adapt `wet_baseline` once the curve settles. |
| `moisture_estimator` | `M_t = (1 − α·c)·M_{t−1} + (α·c)·obs` — confidence-weighted state estimate. |
| `irrigation_policy` | Turn estimate + confidence + environment into the proposed decision and emit a traditional-threshold comparison. |
| `simulator` | Generate streams: dry decline → irrigation → rise → fluctuation → settle → slow decline, with variable water volume, noise, drift, missing gaps, and transient overshoot. |
| `data_io` | The single CSV authority: typed read/write and column validation. |
| `plotting` | The three analysis/evidence figures. |
| `pipeline` | Sequence the modules for one stream. |

## Documentation

- [`docs/architecture.md`](docs/architecture.md) — module map & design rationale
- [`docs/data_flow.md`](docs/data_flow.md) — the per-sample journey & schema
- [`docs/experiment_plan.md`](docs/experiment_plan.md) — how the claims get validated

## For AI agents

Conventions and the core-algorithm hand-off map live in
[`AGENTS.md`](AGENTS.md) (canonical, tool-agnostic) and
[`CLAUDE.md`](CLAUDE.md) (Claude Code notes).

## Roadmap (what's intentionally left for the patent phase)

The baselines are deliberately simple but now expose the two patent ideas
clearly. The remaining real algorithm work — searchable via
`grep -rn "TODO(codex)" src/` — covers: learned/calibrated confidence weighting,
recovery curve fitting beyond sliding-window settle detection, adaptive/Kalman
estimation with uncertainty, optimization-based irrigation policy, and a
metrics/ablation harness for experiments.
