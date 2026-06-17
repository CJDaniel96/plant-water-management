# ESP32 Firmware — PLACEHOLDER

> ⚠️ Firmware is **not** the focus of this phase. This directory only reserves
> the place and records the contract. Do not build the project around it.

## Contract

The firmware's only job is to emit rows matching the canonical schema
(`RAW_COLUMNS` in `src/plant_water_mgmt/schema.py`) — one row per sample, as CSV
over serial (or to an SD card):

```
timestamp,soil_adc,soil_voltage,air_temp_c,air_rh,lux,pressure_hpa,irrigation_event,water_ml
```

As long as the firmware honors this contract, the Python pipeline neither knows
nor cares whether a row came from hardware or the simulator.

## Wiring (reference)

| Sensor | Bus | ESP32 pin (suggested) |
|---|---|---|
| DFRobot capacitive soil | analog | ADC1 (e.g. GPIO34, input-only) |
| HTU21D / BMP180 / BH1750 | I²C | SDA=GPIO21, SCL=GPIO22 |

Notes: GPIO34–39 are input-only and ADC1 works with Wi-Fi on; the ADC is 12-bit
(0–4095) and non-linear near the rails.

## TODO (firmware, later)

- [ ] I²C drivers for HTU21D, BMP180, BH1750FVI.
- [ ] Periodic sampling at a fixed interval; RTC/NTP timestamping.
- [ ] CSV emit over serial matching `RAW_COLUMNS` exactly.
- [ ] `irrigation_event` / `water_ml` from the dosing controller.
- [ ] Optional on-device buffering for dropout resilience.

`main.py` here is a MicroPython stub with the same TODOs.
