"""T043 (feature 022, US2): customers through the writer's contact routes (a fake here); only reference and name are stored."""

from builders import add_special_order
from db.tables import audit_events, special_orders
from proposal_support import h
from special_orders import SpecialOrderError
from sqlalchemy import select


class FakeContacts:
    def __init__(self, down=False):
        self.down, self.created = down, []
        self.people = {501: {"customer_ref": 501, "name": "Ana Sintetica", "phone": "600000001", "email": "ana@example.invalid",
                             "phone_masked": "••••••001", "email_masked": "a•••@example.invalid"}}

    def _up(self):
        if self.down:
            raise SpecialOrderError("customers_unavailable", 503)

    def search(self, q):
        self._up()
        return [p for p in self.people.values() if q.lower() in (p["name"] + p["phone"] + p["email"]).lower()]

    def detail(self, ref):
        self._up()
        return self.people[ref]

    def create(self, body):
        self._up()
        self.created.append(body)
        return {"customer_ref": 777, "name": body["name"]}


def test_disabled_customers_answer_unavailable_and_orders_still_work(api, engine):
    c, _ = api
    c.app.state.contacts = None
    assert c.get("/customers/search", params={"q": "ana"}, headers=h("shop")).json()["detail"] == "customers_unavailable"
    assert c.post("/special-orders", json={"lines": [{"description": "Champu sintetico", "qty": 1}]}, headers=h("shop")).status_code == 201


def test_linking_stores_only_reference_and_name_from_siweb(api, engine):
    c, _ = api
    c.app.state.contacts = FakeContacts()
    with engine.begin() as conn:
        oid, _ = add_special_order(conn, [(None, 1, "pending_link", "x")])
    found = c.get("/customers/search", params={"q": "ana"}, headers=h("shop")).json()["matches"]
    assert found == [{"customer_ref": 501, "name": "Ana Sintetica", "phone_masked": "••••••001", "email_masked": "a•••@example.invalid"}]
    out = c.patch(f"/special-orders/{oid}", json={"version": 1, "customer_ref": 501}, headers=h("shop")).json()
    assert (out["customer_ref"], out["customer_name"], out["customer_state"]) == (501, "Ana Sintetica", "active")
    with engine.connect() as conn:
        row = conn.execute(select(special_orders).where(special_orders.c.id == oid)).first()
        audit = " ".join(str(r.after) for r in conn.execute(select(audit_events)).all())
    assert "600000001" not in str(tuple(row)) and "ana@" not in str(tuple(row))
    assert "Ana" not in audit and "501" in audit


def test_a_probable_duplicate_is_shown_before_creating(api):
    c, _ = api
    fake = c.app.state.contacts = FakeContacts()
    r = c.post("/customers", json={"name": "Ana S.", "phone": "600000001"}, headers=h("shop"))
    assert r.status_code == 409 and r.json()["detail"] == "customer_probable_duplicate" and r.json()["matches"][0]["customer_ref"] == 501
    assert fake.created == []
    r = c.post("/customers", json={"name": "Ana S.", "phone": "600000001", "confirm_no_duplicate": True}, headers=h("shop"))
    assert r.status_code == 201 and r.json() == {"customer_ref": 777, "name": "Ana S."}


def test_creation_needs_a_fresh_second_factor(api):
    c, _ = api
    fake = c.app.state.contacts = FakeContacts()
    r = c.post("/customers", json={"name": "Nueva", "phone": "600000099"}, headers=h("staleshop"))
    assert (r.status_code, r.json()["detail"]) == (403, "auth_mfa_stale") and fake.created == []


def test_siweb_down_keeps_the_order_without_a_customer(api, engine):
    c, _ = api
    c.app.state.contacts = FakeContacts(down=True)
    with engine.begin() as conn:
        oid, _ = add_special_order(conn, [(None, 1, "pending_link", "x")])
    r = c.patch(f"/special-orders/{oid}", json={"version": 1, "customer_ref": 501}, headers=h("shop"))
    assert r.status_code == 503 and r.json()["detail"] == "customers_unavailable"


def test_a_duplicate_found_by_phone_and_by_email_is_listed_once(api):
    c, _ = api
    c.app.state.contacts = FakeContacts()
    r = c.post("/customers", json={"name": "Ana S.", "phone": "600000001", "email": "ana@example.invalid"}, headers=h("shop"))
    assert r.status_code == 409 and [m["customer_ref"] for m in r.json()["matches"]] == [501]


def test_a_customer_missing_while_linking_marks_its_other_orders(api, engine):
    c, _ = api

    class Gone(FakeContacts):
        def detail(self, ref):
            raise SpecialOrderError("unknown_customer", 404)

    c.app.state.contacts = Gone()
    with engine.begin() as conn:
        known, _ = add_special_order(conn, [(None, 1, "pending_link", "x")], customer=(501, "Ana Sintetica"))
        new, _ = add_special_order(conn, [(None, 1, "pending_link", "x")])
    r = c.patch(f"/special-orders/{new}", json={"version": 1, "customer_ref": 501}, headers=h("shop"))
    assert (r.status_code, r.json()["detail"]) == (404, "unknown_customer")
    assert c.get(f"/special-orders/{known}", headers=h("shop")).json()["customer_state"] == "needs_review"
    out = c.get(f"/special-orders/{new}", headers=h("shop")).json()
    assert (out["customer_state"], out["version"]) == ("none", 1)
