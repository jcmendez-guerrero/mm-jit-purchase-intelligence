"""Feature 022 (T050): the journey of test_pipeline_e2e.py with event payloads in Azurite blob storage and no shared folder.

Every service that read or wrote the shared `blobs` volume runs with it removed and `MMI_BLOB_ROOT` empty, so a payload can
only travel as a blob. Needs Docker and about 1.5 GiB of memory: skipped unless RUN_E2E=1. Synthetic data only.
"""

import os
import shutil
import subprocess
import tempfile
import textwrap
from pathlib import Path

import pytest
from test_pipeline_e2e import CORE, ROOT, WORKERS, sql, wait_for

pytestmark = pytest.mark.skipif(not (os.environ.get("RUN_E2E") and shutil.which("docker")), reason="needs Docker and RUN_E2E=1")
PROJECT = f"mmi-e2e-blob-{os.getpid()}"
BLOB_USERS = ("siweb-connector", "forecast-service", "procurement-service", "inventory-worker", "forecast-worker", "procurement-worker")
# the public Azurite development account (documented by Microsoft, also in infra/compose.yaml); not a secret
AZURITE = ("DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;"
           "AccountKey=Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw==;"
           "BlobEndpoint=http://azurite:10000/devstoreaccount1;QueueEndpoint=http://azurite:10001/devstoreaccount1;")


@pytest.fixture(scope="module")
def dc():
    blob_only = "".join(f'  {s}: {{ environment: {{ MMI_BLOB_ROOT: "", MMI_BLOB_CONNECTION: "{AZURITE}" }}, volumes: !reset [] }}\n' for s in BLOB_USERS)
    override = Path(tempfile.mkdtemp()) / "blob-only.yml"
    override.write_text("services:\n  siweb-mock: { ports: !reset [] }\n  api-bff: { ports: !reset [] }\n  web: { ports: !reset [] }\n" + blob_only)
    base = ["docker", "compose", "-p", PROJECT, "-f", str(ROOT / "infra/compose.yaml"), "-f", str(override)]

    def run(*args: str, timeout: int = 900, check: bool = True) -> subprocess.CompletedProcess[str]:
        return subprocess.run([*base, *args], capture_output=True, text=True, timeout=timeout, check=check, cwd=ROOT / "infra")

    try:
        run("up", "-d", "--build", "--wait", "--wait-timeout", "600", *CORE, timeout=1500)
        yield run
    finally:
        run("down", "-v", "--remove-orphans", check=False, timeout=300)


def test_payloads_travel_as_blobs_and_forecasts_follow(dc):
    dc("up", "-d", *WORKERS)
    job = dc("run", "--rm", "-T", "siweb-connector", "sh", "-c", "cd /app/services/siweb-connector && alembic upgrade head >/dev/null 2>&1 && python -m job all", timeout=900)
    assert job.stdout.count("SYNC_OK") == 6 and "SYNC_FAILED" not in job.stdout

    try:
        wait_for(dc, "select (select count(*) from inventory.stock_movements) > 6000 and (select count(*) from inventory.product_segments) > 700", "t")
    except BaseException:
        # the worker's own log (codes only, synthetic data) says why nothing arrived
        print(dc("logs", "--tail", "40", "inventory-worker", check=False).stdout[-6000:])
        raise
    wait_for(dc, "select count(*) from forecasting.forecast_runs where status = 'completed'", "1")
    assert int(sql(dc, "select count(*) from inventory.demand_observations")) > 0
    assert int(sql(dc, "select count(*) from forecasting.forecast_values where eligible")) > 0
    # every stocked product without a forecast states why
    assert sql(dc, "select count(*) from forecasting.forecast_values where not eligible and coalesce(reasons, '') = ''") == "0"
    assert sql(dc, "select count(*) from integration.outbox where status <> 'sent'") == "0"
    assert sql(dc, "select count(*) from inventory.outbox where status <> 'sent'") == "0"
    assert sql(dc, "select count(*) from forecasting.outbox where status <> 'sent'") == "0"

    probe = textwrap.dedent("""
        import os
        from azure.storage.queue import QueueServiceClient
        svc = QueueServiceClient.from_connection_string(os.environ["MMI_QUEUE_CONNECTION"])
        poisoned = sum(svc.get_queue_client(q.name).get_queue_properties().approximate_message_count for q in svc.list_queues() if q.name.endswith("-poison"))
        print("POISON", poisoned)
    """)
    out = dc("exec", "-T", "inventory-worker", "python", "-c", probe, timeout=120).stdout
    assert out.split("POISON", 1)[1].split()[0] == "0"
