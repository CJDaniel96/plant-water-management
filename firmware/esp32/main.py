"""ESP32 firmware — PLACEHOLDER (MicroPython).

NOT the focus of this phase. This stub only documents the intended shape of the
firmware. It does not drive real sensors yet. The Python pipeline depends only
on the CSV *contract* below, never on this code.

Contract: emit one CSV row per sample matching RAW_COLUMNS in
``src/plant_water_mgmt/schema.py``:

    timestamp,soil_adc,soil_voltage,air_temp_c,air_rh,lux,pressure_hpa,irrigation_event,water_ml
"""

# TODO(firmware): real implementation.
#   - init I2C (SDA=21, SCL=22) and drivers for HTU21D / BMP180 / BH1750FVI,
#   - read capacitive soil sensor on an ADC1 pin (e.g. GPIO34), 12-bit,
#   - timestamp via RTC/NTP,
#   - print a CSV header once, then one CSV row per sample at a fixed interval,
#   - source irrigation_event / water_ml from the dosing controller.

SAMPLE_INTERVAL_S = 60
CSV_HEADER = (
    "timestamp,soil_adc,soil_voltage,air_temp_c,air_rh,"
    "lux,pressure_hpa,irrigation_event,water_ml"
)


def main() -> None:
    raise NotImplementedError("ESP32 firmware is a placeholder in this phase.")


if __name__ == "__main__":
    main()
