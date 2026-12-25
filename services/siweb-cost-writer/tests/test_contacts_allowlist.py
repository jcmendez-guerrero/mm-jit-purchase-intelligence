"""T041 (feature 022): contact requests are refused until Gate 0 records the paths; only the confirmed paths and the one host pass."""

import pytest
from contacts.allowlist import CONFIRMED, PROVISIONAL, ContactAllowlist, ContactRefused
from writer.allowlist import GET_PATH, PUT_PATH

H = "https://erp.example.invalid"


@pytest.mark.parametrize("op,method,path", [("search", "GET", "/api/public/contacts?q=ana"), ("detail", "GET", "/api/public/contacts/501"),
                                            ("create", "POST", "/api/public/contacts")])
def test_every_contact_request_is_refused_while_the_paths_are_tbd(op, method, path):
    a = ContactAllowlist("erp.example.invalid")
    assert a.paths == CONFIRMED == type(CONFIRMED)(None, None, None)
    with pytest.raises(ContactRefused, match="path_tbd"):
        a.check(op, method, H + path)


@pytest.mark.parametrize("op,method,url,reason", [
    ("create", "PUT", H + "/api/public/contacts", "method_not_allowed"),
    ("detail", "DELETE", H + "/api/public/contacts/1", "method_not_allowed"),
    ("search", "GET", "https://other.example.invalid/api/public/contacts?q=a", "host_not_allowed"),
    ("search", "GET", "http://erp.example.invalid/api/public/contacts?q=a", "scheme_not_allowed"),
    ("detail", "GET", H + "/api/public/contacts/1/../2", "path_not_normalised"),
    ("detail", "GET", H + "/api/public/contacts/abc", "path_not_allowed"),
    ("detail", "GET", H + "/api/public/contacts/1?expand=all", "query_not_allowed"),
    ("create", "POST", H + "/api/public/inventory/products/1/suppliers/2", "path_not_allowed"),
    ("update", "PUT", H + "/api/public/contacts/1", "path_tbd"),
])
def test_only_the_recorded_operations_pass(op, method, url, reason):
    a = ContactAllowlist("erp.example.invalid", PROVISIONAL)
    with pytest.raises(ContactRefused, match=reason):
        a.check(op, method, url)
    a.check("search", "GET", H + "/api/public/contacts?q=ana")
    a.check("detail", "GET", H + "/api/public/contacts/501")
    a.check("create", "POST", H + "/api/public/contacts")


def test_the_cost_allowlist_is_unchanged():
    assert PUT_PATH.pattern == r"^/api/public/inventory/products/[0-9]+/suppliers/[0-9]+$"
    assert GET_PATH.pattern == r"^/api/public/inventory/products/[0-9]+/suppliers$"
