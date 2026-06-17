"""Enables ``python -m plant_water_mgmt ...``.

All real logic lives in :mod:`plant_water_mgmt.cli`; this module only wires the
process entry point to it so the exit code propagates correctly.
"""

from __future__ import annotations

from plant_water_mgmt.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
