"""Connector job entrypoint (T045): one invocation = one sync window, run by an ACA Job on a night schedule.

    python -m job [movements|warehouses|products|variants|all]

Configuration comes from the environment (see infra/compose.yaml): MMI_SIWEB_BASE_URL, the database settings of mmi_common.pgconnect (MMI_DATABASE_URL locally),
MMI_BLOB_ROOT (local) or MMI_BLOB_ACCOUNT_URL + MMI_BLOB_CONTAINER (Azure), MMI_SIWEB_REQUESTS_PER_HOUR,
and the token via MMI_KEYVAULT_URL/MMI_SIWEB_SECRET_NAME or MMI_SIWEB_TOKEN for local runs.
Exit code 0 = committed or partial (resumes next window), 1 = any kind failed (alerts fire from the run row).
Feature 022: kinds run in the FR-019 order, a kind already complete tonight is skipped, one failing kind does not stop
the others (a rejected token does), and ``SYNC_FAILED reason=`` is always a fixed code, never exception text.
"""

from __future__ import annotations

import logging
import os
import sys
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from allowlist.allowlist import Allowlist
from client.reader import AuthExpiredError, ReaderClient
from client.token import provider_from_env
from contract.check import accept, blocked_kinds, run_check
from db.tables import outbox, sync_checkpoints, sync_runs
from mixing_guard import LocalDataPresentError, assert_no_local_data, is_local_mock
from mmi_common.blobs import RAW_CONTAINER
from mmi_common.busfactory import bus_from_env
from mmi_common.logging import configure_logging
from mmi_common.outbox import relay_once
from mmi_common.pgconnect import db_engine
from mmi_common.time import get_correlation_id, set_correlation_id
from outbox.publisher import SUBSCRIPTIONS, publish_status
from ratelimit.bucket import NightWindow, SlidingAllowance
from sqlalchemy import func, select
from storage.blob import AzureBlobStore, BlobStore, LocalBlobStore
from storage.purge import purge_expired
from sync.per_item import PerItemSync
from sync.runner import MovementSync
from sync.snapshot import SnapshotSync

log = logging.getLogger("siweb-connector.job")
KINDS = ("warehouses", "products", "variants", "movements", "lots", "supplier_costs", "purge")


def build_store() -> BlobStore:
    if root := os.environ.get("MMI_BLOB_ROOT"):
        return LocalBlobStore(Path(root))
    if (conn := os.environ.get("MMI_BLOB_CONNECTION")) and os.environ.get("MMI_ENV", "dev") == "dev":     # Azurite only
        return AzureBlobStore.from_connection_string(conn, os.environ.get("MMI_BLOB_CONTAINER", RAW_CONTAINER))
    return AzureBlobStore(os.environ["MMI_BLOB_ACCOUNT_URL"], os.environ.get("MMI_BLOB_CONTAINER", RAW_CONTAINER))


def relay_events(engine, bus=None) -> int:  # type: ignore[no-untyped-def]
    """T146: send committed sync events to their subscribers (inventory-in, procurement-in) through the transactional outbox."""
    if bus is None:
        if not (os.environ.get("MMI_QUEUE_CONNECTION_STRING") or os.environ.get("MMI_QUEUE_CONNECTION") or os.environ.get("MMI_QUEUE_URL")):
            log.warning("RELAY_SKIPPED no queue configured; events stay in the outbox")
            return 0
        bus = bus_from_env()
    with engine.begin() as conn:
        return relay_once(conn, outbox, bus, SUBSCRIPTIONS)


def night_start(now: datetime, window: NightWindow = NightWindow()) -> datetime:
    """Start (UTC) of the current or last night window, so "complete tonight" means since then."""
    from zoneinfo import ZoneInfo
    local = now.astimezone(ZoneInfo(window.tz))
    start = local.replace(hour=window.start.hour, minute=window.start.minute, second=0, microsecond=0)
    return (start if start <= local else start - timedelta(days=1)).astimezone(UTC)


def done_tonight(engine, now: datetime) -> set[str]:  # type: ignore[no-untyped-def]
    since = night_start(now)
    with engine.connect() as conn:
        rows = conn.execute(select(sync_runs.c.kind, sync_runs.c.finished_at).where(sync_runs.c.status == "committed")).all()
    return {r.kind for r in rows if r.finished_at is not None and (r.finished_at if r.finished_at.tzinfo else r.finished_at.replace(tzinfo=UTC)) >= since}


def suppliers_first(engine) -> bool:  # type: ignore[no-untyped-def]
    """Stock detail and supplier lists take turns, one whole cycle each (SC-006): a new ``lots`` cycle waits for the supplier cycle that is
    unfinished, or due because the last ``lots`` cycle ended after the last supplier one."""
    with engine.connect() as conn:
        open_ = {r.kind for r in conn.execute(select(sync_checkpoints)).all() if r.backfill_cursor}
        last = {k: conn.execute(select(func.max(sync_runs.c.finished_at)).where(sync_runs.c.kind == k, sync_runs.c.status == "committed")).scalar()
                for k in ("lots", "supplier_costs")}
    if "lots" in open_ or "supplier_costs" in open_:
        return "lots" not in open_
    return last["lots"] is not None and (last["supplier_costs"] is None or last["supplier_costs"] < last["lots"])


def build_reader(base: str, engine, wait_for_budget: bool) -> tuple[ReaderClient, Allowlist]:  # type: ignore[no-untyped-def]
    host = urlsplit(base)
    allowlist = Allowlist(host.hostname or "", allow_http=host.scheme == "http" and bool(os.environ.get("MMI_ALLOW_HTTP")))
    reader = ReaderClient(
        http=httpx.Client(timeout=30), base_url=base, allowlist=allowlist, wait_for_budget=wait_for_budget,
        bucket=SlidingAllowance(int(os.environ.get("MMI_SIWEB_REQUESTS_PER_HOUR", "500")), engine), tokens=provider_from_env())
    return reader, allowlist


def check(argv: list[str]) -> int:
    """``python -m job check`` (any hour, at most 44 requests) or ``python -m job check --accept <kind>``."""
    engine = db_engine()
    if argv[:1] == ["--accept"] and len(argv) == 2:
        return accept(engine, argv[1])
    if argv:
        print("usage: python -m job check [--accept <kind>]", file=sys.stderr)
        return 2
    reader, _ = build_reader(os.environ["MMI_SIWEB_BASE_URL"].rstrip("/"), engine, wait_for_budget=False)
    return run_check(reader, engine)


def run(kinds: list[str], enforce_window: bool = True, bus=None, now: datetime | None = None) -> int:  # type: ignore[no-untyped-def]
    base = os.environ["MMI_SIWEB_BASE_URL"].rstrip("/")
    window_applies = now is not None or enforce_window
    now = now or datetime.now(UTC)
    if window_applies and not NightWindow().is_open(now) and not os.environ.get("MMI_IGNORE_NIGHT_WINDOW"):
        log.info("outside the night window; nothing to do")
        return 0
    engine, store = db_engine(), build_store()
    reader, allowlist = build_reader(base, engine, wait_for_budget=True)
    try:
        assert_no_local_data(engine, base)            # MMI 004: locally loaded data and the real ERP are never mixed
    except LocalDataPresentError as exc:
        log.error("SYNC_FAILED reason=%s", exc.code)
        return 1
    code = 0
    issues: list[dict] = []
    reasons: dict[str, str] = {}
    suppliers_open = False                                 # its cycle is still unfinished after this run's turn
    skip = done_tonight(engine, now) if window_applies else set()
    blocked = set() if is_local_mock(base) else blocked_kinds(engine, kinds)   # feature 022: the real ERP needs a passing check
    order = sorted(set(kinds), key=KINDS.index)            # FR-019: catalogue and totals, movements, stock detail, suppliers
    turn = {"lots", "supplier_costs"} <= set(order) and suppliers_first(engine)
    if turn:
        order.remove("supplier_costs")
        order.insert(order.index("lots"), "supplier_costs")
    for kind in order:
        if kind in skip and kind != "purge":
            log.info("SYNC_SKIPPED kind=%s complete tonight", kind)
            continue
        if kind == "lots" and turn and suppliers_open:
            log.info("SYNC_WAITING kind=lots the supplier cycle goes first")
            continue
        if kind in blocked:
            log.error("SYNC_BLOCKED kind=%s", kind)
            log.error("SYNC_FAILED kind=%s reason=check_required", kind)
            reasons[kind], code = "check_required", 1
            continue
        try:
            if kind == "purge":      # retention: delete raw payloads past expires_at (no ERP request is made)
                n = purge_expired(engine, store, datetime.now(UTC))
                log.info("PURGE_OK removed=%s", n)
                continue
            if kind == "movements":
                result = MovementSync(reader, engine, store).run()
            elif kind in ("lots", "supplier_costs"):
                result = PerItemSync(reader, engine, store, kind).run()
            else:
                result = SnapshotSync(reader, engine, store, kind).run()
            issues += result.issues
            suppliers_open = suppliers_open or (kind == "supplier_costs" and result.status == "partial")
            log.info("sync %s: %s fetched=%s stored=%s errors=%s reconciled=%s requests=%s", kind, result.status,
                     result.fetched, result.stored, result.errors, result.reconciled, result.requests_used)
            if result.status == "failed":
                reasons[kind], code = result.reason or "error", 1
                log.error("SYNC_FAILED kind=%s reason=%s", kind, reasons[kind])
                if result.reason == "token_rejected":
                    break                                      # as below: nothing else is asked for
            elif result.reason:
                log.warning("SYNC_PARTIAL kind=%s reason=%s", kind, result.reason)
                reasons[kind] = result.reason
            elif result.status == "committed":
                log.info("SYNC_OK kind=%s", kind)
            elif result.status == "partial":
                log.warning("QUOTA_DENIED kind=%s requests=%s", kind, result.requests_used)
        except AuthExpiredError:
            log.error("SYNC_FAILED kind=%s reason=token_rejected", kind)
            reasons[kind], code = "token_rejected", 1
            break                                          # a rejected token stops everything at once
        except Exception as exc:
            # the exception text can hold ERP data: only its type and a fixed code are logged
            log.error("SYNC_FAILED kind=%s reason=error type=%s", kind, type(exc).__name__)
            reasons[kind], code = "error", 1                # the other kinds still run
    with engine.begin() as conn:                           # feature 022: every run, also a failed one, reports the state of all kinds
        publish_status(conn, store, str(uuid.uuid4()), datetime.now(UTC), reasons, issues, get_correlation_id() or set_correlation_id())
    relay_events(engine, bus)
    if allowlist.refusals:
        log.error("ALLOWLIST_REFUSED count=%s", len(allowlist.refusals))
        code = 1
    return code


def main(argv: list[str]) -> int:
    configure_logging()
    arg = argv[1] if len(argv) > 1 else "all"
    if arg == "check":
        return check(argv[2:])
    if arg != "all" and arg not in KINDS:
        print(f"usage: python -m job [{'|'.join(KINDS)}|all|check [--accept <kind>]]", file=sys.stderr)
        return 2
    return run(list(KINDS) if arg == "all" else [arg])


if __name__ == "__main__":
    sys.exit(main(sys.argv))
