"""inventory-service entrypoint: health/auth wiring plus the inventory API."""

import os

from api.routes import build_router
from mmi_common.blobs import blobs_from_env
from mmi_common.pgconnect import db_configured
from mmi_common.service import create_service_app

app = create_service_app("inventory-service")
app.include_router(build_router(app))
if db_configured():                  # rule changes announce themselves so the forecast is recomputed (T094)
    app.state.blob_writer = blobs_from_env(default_root="/tmp/mmi-inventory")  # noqa: S108 - local default only


def _wire_forecast() -> None:
    url = os.environ.get("MMI_FORECAST_URL")
    if not (db_configured() and url):
        return
    from dashboard.forecast_source import HttpForecastMeans
    from mmi_common.servicetoken import service_token
    from quality.eligibility_source import HttpForecastEligibility

    token = os.environ.get("MMI_FORECAST_TOKEN") or (lambda: service_token("api://mmi-forecast-service", "svc-inventory", ["viewer"]))
    app.state.forecast_means = HttpForecastMeans(url, token)
    app.state.forecast_eligibility = HttpForecastEligibility(url, token)          # feature 018: the portfolio's eligibility and confidence per product


app.router.on_startup.append(_wire_forecast)
