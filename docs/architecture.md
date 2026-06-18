# Architecture

This document is the module map and the "why" behind the structure. For how a
single sample flows through the system see [`data_flow.md`](data_flow.md); for
the validation roadmap see [`experiment_plan.md`](experiment_plan.md).

## Design principles

1. **Low coupling, one responsibility per module.** Each stage of the pipeline
   is an independent module with its own config dataclass and unit tests. They
   communicate through plain values, not shared mutable state.
2. **Stdlib dataclasses, not a framework.** Data structures live in
   [`schema.py`](../src/plant_water_mgmt/schema.py) as `@dataclass`. No pydantic,
   no ORM, no web layer, no database — everything is files in / files out.
3. **The pipeline only sequences; modules compute.**
   [`pipeline.py`](../src/plant_water_mgmt/pipeline.py) owns the per-sample
   ordering and nothing else.
4. **Baseline now, patent algorithm later.** Every core module ships a simple,
   interpretable v1 and carries explicit `TODO(codex)` markers where the real
   method goes. See [`AGENTS.md`](../AGENTS.md) for the hand-off map.
5. **Outputs are evidence.** The processed CSV and figures are designed to be
   dropped straight into experiment reports and patent exhibits.

## Module map

| Module | Responsibility | Key types | State? |
|---|---|---|---|
| `schema.py` | Canonical data structures + CSV column order | `SensorReading`, `ModelRecord`, `RecoveryPhase`, `WateringDecision` | no |
| `sensor_normalizer.py` | Raw ADC/voltage → normalized moisture [0,1] (min-max) | `SensorNormalizer`, `NormalizerConfig` | no |
| `confidence_model.py` | Observation trust score [0,1] from range / stability / recovery / environment / missing data | `BaselineConfidenceModel`, `ConfidenceFactors`, `ConfidenceConfig` | yes (history, timestamp gap) |
| `recovery_calibrator.py` | Post-irrigation phase machine; adapts `wet_baseline`; emits settle/degraded debug | `RecoveryCalibrator`, `RecoveryState`, `RecoveryConfig` | yes |
| `moisture_estimator.py` | Confidence-weighted state estimate | `MoistureEstimator`, `EstimatorConfig` | yes |
| `irrigation_policy.py` | Proposed confidence-aware decision + traditional threshold comparison | `IrrigationPolicy`, `IrrigationAdvice`, `PolicyConfig` | yes (cooldown) |
| `simulator.py` | Synthetic sensor streams (water volume/noise/drift/missing/spike) | `generate_readings`, `SimulatorConfig` | no |
| `data_io.py` | CSV read/write + column validation (single I/O authority) | `read_readings`, `write_readings`, `write_records`, `read_records_df` | no |
| `plotting.py` | Three analysis/evidence figures | `plot_moisture`, `plot_confidence`, `plot_recovery`, `plot_all` | no |
| `pipeline.py` | Orchestrates one stream through all stages | `run_pipeline`, `PipelineConfig` | — |
| `cli.py` / `__main__.py` | `simulate` / `run` / `plot` commands | `main` | — |

## Pipeline ordering (and why)

```
SensorReading
     │
     ▼
1. normalize ─────────────► normalized_moisture
     │
     ▼
2. recovery.observe ──────► RecoveryState (phase, wet_baseline)
     │   needs irrigation_event; its phase is an input to confidence
     ▼
3. confidence.score ──────► confidence + decomposed factors
     │
     ▼
4. estimator.update ──────► estimated_moisture
     │   M_t = (1 - α·c)·M_{t-1} + (α·c)·observation
     ▼
5. policy.decide ─────────► proposed decision + traditional comparison
     │
     ▼
ModelRecord
```

The order is deliberate: the **recovery phase must be known before confidence**
is scored (a just-irrigated sample is inherently less trustworthy), and
**confidence must exist before the estimator** can weight the observation. This
ordering is the structural expression of the patent's two core ideas —
*observation-confidence weighting* and *post-irrigation recovery calibration*.

## Configuration strategy

Each module owns a small `*Config` dataclass with sane defaults.
`PipelineConfig` simply aggregates them (`field(default_factory=...)`), so a
caller can override one knob without touching the others and modules never
import each other's configs. There is no global config singleton.

## Statefulness

`run_pipeline` instantiates the stateful components (confidence, recovery,
estimator, and the policy cooldown) **once per call**, so one invocation
corresponds to one continuous sensor stream. To process a new stream, call
`run_pipeline` again — there is no hidden global state to reset.

## Directory layout

```
plant-water-management/
├── src/plant_water_mgmt/     # the package (one file per responsibility)
├── tests/                    # one test module per core module
├── data/
│   ├── raw/                  # real captured sensor CSVs (gitignored)
│   ├── processed/            # cleaned inputs (gitignored)
│   └── simulation/           # generated synthetic CSVs (gitignored)
├── outputs/
│   ├── figures/              # generated PNGs (gitignored)
│   └── patent_evidence/      # curated exhibits for the patent (gitignored)
├── docs/                     # this folder
└── firmware/esp32/           # PLACEHOLDER firmware (not the project's focus)
```
