# Experiment Plan

The goal is to generate **evidence for the patent claims** and a defensible
performance story. The two claims under test:

* **C1 — Observation-confidence weighting** improves moisture estimation
  robustness against noise, transients, and bad readings versus an unweighted
  baseline.
* **C2 — Post-irrigation recovery calibration** detects the settle point and
  adapts the wet baseline, keeping normalization accurate as the sensor drifts.

## Phasing

### Phase A — Simulation-first (current)
No hardware required. Use [`simulator.py`](../src/plant_water_mgmt/simulator.py)
to produce controlled scenarios with known ground truth and ablate the method.

### Phase B — Hardware-in-the-loop (later)
Replace simulated CSVs with real captures from the ESP32 rig (same 9-column
schema), then re-run the identical pipeline and figures.

## Hardware (Phase B)

| Item | Role |
|---|---|
| ESP-WROOM-32 DevKit V1 | MCU, ADC, I²C master, timestamping |
| DFRobot Gravity capacitive soil sensor | soil moisture (analog) |
| CJMCU HTU21D + BMP180 + BH1750FVI | air temp/RH, pressure, lux (I²C) |
| Breadboard + jumper wires | wiring |

Capture target: a multi-day stream across ≥1 dry-down / irrigation / recovery
cycle, logged to CSV (firmware TODO).

## Scenarios (simulator)

| ID | Config emphasis | Tests |
|---|---|---|
| S0 | defaults | baseline sanity / golden run |
| S1 | high `noise_std` | C1 — does weighting beat a raw/EMA baseline? |
| S2 | `transient_spike` large | C1 — is the post-irrigation spike rejected? |
| S3 | `missing_rate` > 0 | robustness to dropouts (gaps in timestamps) |
| S4 | `drift_per_step` > 0 | C2 — does recovery calibration track the drift? |
| S5 | low/medium/high `water_ml` | C2 — does recovery target and calibration respond to irrigation volume? |

## Metrics

Because the simulator knows the true moisture curve, compute against it:

* **RMSE / MAE** of `estimated_moisture` vs. ground truth (weighted vs.
  unweighted ablation → C1).
* **Transient rejection**: peak error in the first N samples after irrigation.
* **Settle-point error**: detected settle time vs. true plateau onset (→ C2).
* **Baseline tracking error**: adapted `wet_baseline` vs. true wet value under
  drift (→ C2).
* **Decision quality**: precision/recall of `IRRIGATE` vs. a labelled need.
* **Decision comparison**: disagreement count between
  `traditional_watering_decision` and `proposed_watering_decision`, especially
  around transient recovery windows.

> The simulator must expose a ground-truth moisture column before these metrics
> can be computed — see the `TODO(codex)` at the bottom of `simulator.py`.

## Patent-evidence artifacts

Curate the strongest runs into `outputs/patent_evidence/`:

* the three figures per scenario (raw-vs-estimated, confidence, recovery),
* confidence-factor traces (`confidence_range`, `confidence_stability`,
  `confidence_recovery`, `confidence_environment`, `confidence_missing_data`),
* recovery debug traces (`recovery_stability`, `recovery_plateau_raw`,
  `recovery_degraded`, `wet_baseline`),
* a decision-comparison table using `traditional_*`, `proposed_*`, and
  `decision_disagreement`,
* an ablation table (weighted vs. unweighted metrics),
* the exact config used (for reproducibility),
* a short caption per exhibit mapping it to claim C1 or C2.

## Reproducibility

Every run is reproducible from a `seed`. Record the `SimulatorConfig` /
`PipelineConfig` alongside each artifact. Keep one **golden run** (S0, fixed
seed) so regressions in the method are visible as figure/metric diffs.

## Open work (hand to Codex)

1. Add ground-truth column + a metrics module (`RMSE`, transient error, …).
2. Implement the weighted-vs-unweighted ablation harness.
3. Build the `patent_evidence` export (figures + config + captions) command.
4. After hardware capture, validate the simulator against real recovery curves.
