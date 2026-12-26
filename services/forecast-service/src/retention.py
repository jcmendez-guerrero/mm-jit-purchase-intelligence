"""Retention job (T066, feature 018): removes explanations and backtest results older than five years. Run on a schedule, scale to zero.

    python -m retention          one pass, exit code 0
"""

from __future__ import annotations

import logging
import sys

from mmi_common.logging import configure_logging
from mmi_common.pgconnect import db_engine
from runs.retention import purge

log = logging.getLogger("forecast.retention")


def main() -> int:
    configure_logging()
    try:
        with db_engine().begin() as conn:
            counts = purge(conn)
    except Exception:
        log.exception("RETENTION_FAILED")
        return 1
    log.info("retention pass: %s", counts)
    return 0


if __name__ == "__main__":
    sys.exit(main())
