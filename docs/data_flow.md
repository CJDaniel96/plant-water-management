# Data Flow

How data enters, moves through, and leaves the system. See
[`architecture.md`](architecture.md) for the module map.

## 1. Source: ESP32 firmware

The ESP32 samples the sensors and emits one row per sample with these **9 raw
fields** (see `RAW_COLUMNS` in [`schema.py`](../src/plant_water_mgmt/schema.py)):

| Field | Type | Unit | Source hardware |
|---|---|---|---|
| `timestamp` | ISO-8601 datetime | — | ESP32 clock |
| `soil_adc` | int | 0–4095 (12-bit) | DFRobot capacitive sensor (analog) |
| `soil_voltage` | float | volts | same, as voltage |
| `air_temp_c` | float | °C | HTU21D |
| `air_rh` | float | %RH | HTU21D |
| `lux` | float | lux | BH1750FVI |
| `pressure_hpa` | float | hPa | BMP180 |
| `irrigation_event` | bool | — | controller / manual flag |
| `water_ml` | float | mL | dosing estimate |

> In this phase the firmware is a **placeholder** (see `firmware/esp32/`). The
> [`simulator`](../src/plant_water_mgmt/simulator.py) produces the same 9-field
> rows so the whole pipeline can run without hardware.

## 2. Ingestion & validation

`data_io.read_readings(path)` loads a CSV, **validates that all 9 columns are
present** (raises `SchemaError` otherwise), and coerces each row into a typed
`SensorReading`. This is the only place external data is trusted/validated.

## 3. Per-sample processing

Each `SensorReading` flows through `run_pipeline` in this fixed order. The
right column lists which derived fields each stage produces.

| # | Stage | Reads | Produces |
|---|---|---|---|
| 1 | `sensor_normalizer` | `soil_voltage` (or `soil_adc`) | `normalized_moisture` |
| 2 | `recovery_calibrator` | `normalized`, raw value, `irrigation_event` | `recovery_phase`, `wet_baseline` |
| 3 | `confidence_model` | reading, `normalized`, `recovery_phase` | `confidence` |
| 4 | `moisture_estimator` | `normalized`, `confidence` | `estimated_moisture` |
| 5 | `irrigation_policy` | `estimated_moisture`, `confidence`, reading | `watering_score`, `watering_decision` |

### The confidence-weighted update (stage 4)

```
M_t = (1 - α · c) · M_{t-1} + (α · c) · observation
```

* `c` — confidence in [0,1] from stage 3.
* `α` — max responsiveness (`EstimatorConfig.alpha`, default 0.5).
* `c = 0` holds the estimate; `c = 1` moves it toward the observation at `α`.

This is why, right after irrigation, the estimate **lags** the raw spike: the
recovery phase lowers `c`, so the transient over-wet reading is distrusted.

## 4. State carried across samples

Most stages are pure, but three carry state for the duration of a stream:

* **confidence_model** — a short rolling history of normalized values (for the
  short-term stability factor).
* **recovery_calibrator** — the current phase, samples-since-event, the
  adapting `wet_baseline`, and buffers used to detect the settle point.
* **moisture_estimator** — the running estimate `M_{t-1}`.

## 5. Output: processed records

`run_pipeline` returns a list of `ModelRecord` (the 9 raw fields +
8 derived fields). `data_io.write_records` writes them as CSV in `MODEL_COLUMNS`
order:

```
<9 raw fields>, normalized_moisture, confidence, estimated_moisture,
recovery_phase, wet_baseline, dry_baseline, watering_score, watering_decision
```

* `recovery_phase` and `watering_decision` are serialized as their enum
  **values** (`"recovering"`, `"irrigate"`, …).
* `wet_baseline` / `dry_baseline` are in **raw units** (volts by default);
  `wet_baseline` changes over time as the calibrator adapts it, `dry_baseline`
  is currently constant.

## 6. Figures

`plotting.plot_all(df, dir)` reads a processed CSV (via
`data_io.read_records_df`) and writes three PNGs:

1. `moisture_raw_vs_estimated.png` — raw normalized vs. estimated moisture.
2. `confidence_over_time.png` — the confidence trace.
3. `irrigation_recovery.png` — recovery-phase bands + irrigation markers.

## End-to-end

```
ESP32 / simulator → raw CSV → read_readings → run_pipeline → ModelRecord[]
   → write_records → processed CSV → read_records_df → plot_all → figures
```
