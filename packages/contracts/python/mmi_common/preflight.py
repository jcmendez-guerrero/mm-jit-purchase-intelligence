"""Deployment verification (ADR-027): can this workload reach what it needs, with its own identity?

Run by each migration job: ``python -m mmi_common.preflight [own-queue]``. It never contacts the ERP. The output holds fixed
names and exception types only: the text of an exception can carry addresses and identifiers, and the log is copied around.
"""

from __future__ import annotations

import logging
import os
import sys
import time
from collections.abc import Callable
from functools import partial

import httpx

from .logging import configure_logging
from .servicetoken import service_token

log = logging.getLogger("mmi.preflight")
START_WAIT_S = 60          # a called service may be scaled to zero


class MissingRoleError(Exception):
    """The token was accepted but does not carry the role the caller needs."""


def _queue(url: str, own_queue: str | None) -> None:
    from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]

    if own_queue is None:          # a sender only: the right to send cannot be proved without sending
        DefaultAzureCredential().get_token("https://storage.azure.com/.default")
        return
    from azure.storage.queue import QueueServiceClient

    QueueServiceClient(url, credential=DefaultAzureCredential()).get_queue_client(own_queue).peek_messages(max_messages=1)


def _blob(url: str, container: str) -> None:
    from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]
    from azure.storage.blob import BlobServiceClient  # type: ignore[import-not-found]

    next(iter(BlobServiceClient(url, credential=DefaultAzureCredential()).get_container_client(container).list_blobs(results_per_page=1)), None)


def _erp_secret(vault: str, name: str) -> None:
    from azure.identity import DefaultAzureCredential  # type: ignore[import-not-found]
    from azure.keyvault.secrets import SecretClient  # type: ignore[import-not-found]

    if not SecretClient(vault_url=vault, credential=DefaultAzureCredential()).get_secret(name).value:
        raise ValueError("empty secret")


def _neighbour(url: str, service: str) -> None:
    headers = {"Authorization": f"Bearer {service_token(f'api://mmi-{service}', 'svc-preflight', ['viewer'])}"}
    deadline = time.monotonic() + START_WAIT_S
    while True:
        try:
            answer = httpx.get(f"{url.rstrip('/')}/whoami", headers=headers, timeout=30)
            if answer.status_code < 500 or time.monotonic() > deadline:
                break
        except httpx.TransportError:
            if time.monotonic() > deadline:
                raise
        time.sleep(5)
    answer.raise_for_status()
    if "viewer" not in answer.json()["roles"]:
        raise MissingRoleError


def _checks(own_queue: str | None) -> list[tuple[str, Callable[[], None]]]:
    env = os.environ.get
    checks: list[tuple[str, Callable[[], None]]] = []
    if url := env("MMI_QUEUE_URL"):
        checks.append(("queue", partial(_queue, url, own_queue)))
    for account, containers in (("MMI_BLOB_ACCOUNT_URL", ("MMI_BLOB_CONTAINER", "MMI_EVENT_CONTAINER")), ("MMI_SEED_ACCOUNT_URL", ("MMI_SEED_CONTAINER",))):
        checks += [("blob", partial(_blob, url, name)) for c in containers if (url := env(account)) and (name := env(c))]
    if (vault := env("MMI_KEYVAULT_URL")) and (secret := env("MMI_SIWEB_SECRET_NAME")):
        checks.append(("erp_secret", partial(_erp_secret, vault, secret)))
    for setting, service in (("MMI_INVENTORY_URL", "inventory-service"), ("MMI_FORECAST_URL", "forecast-service")):
        if url := env(setting):
            checks.append((service, partial(_neighbour, url, service)))
    return checks


def main(argv: list[str]) -> int:
    configure_logging()
    logging.getLogger("azure").setLevel(logging.CRITICAL)          # its warnings describe the credential chain with identifiers
    if os.environ.get("MMI_ENV", "dev") == "dev":
        return 0
    failed = False
    for dependency, check in _checks(argv[0] if argv else None):
        try:
            check()
        except Exception as exc:
            failed = True
            log.error("PREFLIGHT_FAILED dependency=%s type=%s", dependency, "missing_role" if isinstance(exc, MissingRoleError) else type(exc).__name__)
    if not failed:
        log.info("PREFLIGHT_OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
