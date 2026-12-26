"""Forecast job entrypoint (T069): one invocation = one forecast run, started after inventory.demand.updated.v1.

    python -m job

Environment: the database settings of mmi_common.pgconnect (MMI_DATABASE_URL locally), MMI_INVENTORY_URL, MMI_INVENTORY_TOKEN (dev) and MMI_BLOB_ROOT (local) or the Azure
account settings. Exit code 0 on success or when an identical run already exists, 1 on failure.
"""

from __future__ import annotations

import logging
import os
import sys

from mmi_common.blobs import blobs_from_env
from mmi_common.logging import configure_logging
from mmi_common.pgconnect import db_engine
from runs.runner import run_forecast
from runs.sources import InventoryHttpSource

log = logging.getLogger("forecast-service.job")


def main() -> int:
    configure_logging()
    try:
        engine = db_engine()
        source = InventoryHttpSource(os.environ["MMI_INVENTORY_URL"], os.environ["MMI_INVENTORY_TOKEN"])
        writer = blobs_from_env(default_root="/tmp/mmi-forecast")  # noqa: S108 - local default only
        result = run_forecast(engine, source, writer)
    except Exception:
        log.exception("FORECAST_FAILED")
        return 1
    log.info("FORECAST_OK run=%s reused=%s total=%s eligible=%s adopted=%s", result.run_id, result.reused, result.total, result.eligible, result.adopted)
    return 0


if __name__ == "__main__":
    sys.exit(main())
