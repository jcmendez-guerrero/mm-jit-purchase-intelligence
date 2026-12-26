"""Feature 014 (T006): the live-stack seed loader puts the synthetic reference dataset into a database, once, and only on this machine."""

import importlib.util
import itertools
from pathlib import Path

import pytest

SEED = Path(__file__).resolve().parents[1] / "live-stack" / "seed.py"


@pytest.fixture(scope="module")
def seed_module():
    spec = importlib.util.spec_from_file_location("live_stack_seed", SEED)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_seeded_database_shows_the_documented_totals(seed_module, tmp_path):
    from dashboard.kpis import compute_summary
    from reference_dataset import TODAY
    from sqlalchemy import create_engine

    url = f"sqlite:///{tmp_path / 'seed.db'}"
    out = seed_module.seed(url, create_tables=True)
    assert out["variants"] == 5 and out["lots"] == 7 and out["aggregate_rows"] > 0
    with create_engine(url).connect() as c:
        s = compute_summary(c, TODAY)
    assert float(s.inventory_value) == 100.0                  # TOTALS.md: stock value for all warehouses
    assert float(s.expiring_value) == 60.0


def test_a_second_run_is_refused_so_the_fixture_never_mixes_with_other_data(seed_module, tmp_path):
    url = f"sqlite:///{tmp_path / 'twice.db'}"
    seed_module.seed(url, create_tables=True)
    with pytest.raises(seed_module.SeedRefused, match="already holds products"):
        seed_module.seed(url)


def test_a_database_that_is_not_on_this_machine_is_refused_before_any_connection(seed_module):
    with pytest.raises(seed_module.SeedRefused, match="this machine"):
        seed_module.seed("postgresql+psycopg://inventory_svc:x@db.example.com:5432/mmi")


def test_the_cli_exits_with_a_message_and_status_2_on_refusal(seed_module, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["seed.py", "--database-url", "postgresql+psycopg://u:x@db.example.com/mmi"])
    assert seed_module.main() == 2
    assert "seed refused" in capsys.readouterr().err


# --- feature 023 (T043): the large dataset, here in a smaller size

AUDIT_DDL = """CREATE TABLE audit_events (id INTEGER PRIMARY KEY AUTOINCREMENT, ts DATETIME NOT NULL, actor VARCHAR(120) NOT NULL, action VARCHAR(40) NOT NULL, entity VARCHAR(30) NOT NULL,
entity_id VARCHAR(60) NOT NULL, "before" JSON, "after" JSON, prev_hash VARCHAR(64) NOT NULL UNIQUE, hash VARCHAR(64) NOT NULL)"""


def test_the_large_option_loads_products_demand_and_the_audit(seed_module, tmp_path):
    from generator.large import audit_entries, large_dataset
    from sqlalchemy import create_engine

    url, bff = f"sqlite:///{tmp_path / 'large.db'}", f"sqlite:///{tmp_path / 'bff.db'}"
    with create_engine(bff).begin() as c:
        c.exec_driver_sql(AUDIT_DDL)
    data = large_dataset(products=300, days=200)
    out = seed_module.seed_large(url, bff, create_tables=True, data=data, audit=audit_entries(400))
    assert out["variants"] == 300 and out["audit_entries"] == 400 and out["aggregate_rows"] > 0
    with create_engine(url).connect() as c:
        one = lambda sql: c.exec_driver_sql(sql).scalar()                                        # noqa: E731
        assert one("select count(*) from variants") == 300 and one("select count(*) from product_segments") == 300
        assert one("select sum(demand_qty) from demand_observations") == sum(max(q, 0) for q in data.truth["demand"].values())
        assert one("select max(day) from demand_observations") <= "2026-11-09"
        untracked = {v["id"] for v in data.variants if v["is_infinite_stock"] or data.products[v["product_id"] - 1]["product_type"] == "service"}
        assert one("select sum(on_hand) from stock_snapshots where warehouse_id = -1") == sum(lot["quantity"] for lot in data.lots if lot["variant_id"] not in untracked)
        assert untracked and one("select count(*) from stock_snapshots where warehouse_id = -1") == 300 - len(untracked)
    with create_engine(bff).connect() as c:
        assert c.exec_driver_sql("select count(*) from audit_events").scalar() == 400


def test_the_large_option_has_the_same_refusals(seed_module, tmp_path, monkeypatch, capsys):
    url = f"sqlite:///{tmp_path / 'full.db'}"
    seed_module.seed(url, create_tables=True)
    with pytest.raises(seed_module.SeedRefused, match="already holds products"):
        seed_module.seed_large(url)
    fresh = tmp_path / "fresh.db"
    with pytest.raises(seed_module.SeedRefused, match="this machine"):
        seed_module.seed_large(f"sqlite:///{fresh}", "postgresql+psycopg://bff_svc:x@db.example.com:5432/mmi", create_tables=True)
    assert not fresh.exists()                                                                    # nothing is written when either host is refused
    monkeypatch.setattr("sys.argv", ["seed.py", "--large", "--database-url", "postgresql+psycopg://u:x@db.example.com/mmi"])
    assert seed_module.main() == 2 and "seed refused" in capsys.readouterr().err


def test_the_audit_continues_the_chain_already_in_the_database(seed_module, tmp_path, monkeypatch):
    from generator import large
    from sqlalchemy import create_engine

    bff = f"sqlite:///{tmp_path / 'chain.db'}"
    with create_engine(bff).begin() as c:
        c.exec_driver_sql(AUDIT_DDL)
        c.exec_driver_sql("insert into audit_events (ts, actor, action, entity, entity_id, prev_hash, hash) values ('2026-11-01', 'a', 'admin.rerun', 'e', 'x', ?, ?)", ("0" * 64, "f" * 64))
    full = large.audit_entries
    monkeypatch.setattr(large, "audit_entries", lambda **kw: full(5, **kw))
    assert seed_module._seed_audit(bff, None) == 5
    with create_engine(bff).connect() as c:
        rows = c.exec_driver_sql("select prev_hash, hash from audit_events order by id").all()
    assert all(b[0] == a[1] for a, b in itertools.pairwise(rows)) and rows[0][1] == "f" * 64
