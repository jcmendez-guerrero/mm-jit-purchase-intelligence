"""Feature 023 (T011): the first load reads movements from the start, once, whatever position an older version left."""

import importlib.util
from datetime import UTC, datetime
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from db.tables import sync_checkpoints
from sqlalchemy import insert, select

MIGRATION = Path(__file__).resolve().parents[2] / "migrations" / "versions" / "0004_reset_movement_position.py"


def test_only_the_movement_position_is_removed(engine):
    spec = importlib.util.spec_from_file_location("m0004", MIGRATION)
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)
    assert migration.down_revision == "0003"
    with engine.begin() as c:
        for kind in ("movements", "lots"):
            c.execute(insert(sync_checkpoints).values(kind=kind, last_movement_id=7, last_created_at=datetime(2026, 12, 1, tzinfo=UTC)))
        with Operations.context(MigrationContext.configure(c)):
            migration.upgrade()
        assert c.execute(select(sync_checkpoints.c.kind)).scalars().all() == ["lots"]
