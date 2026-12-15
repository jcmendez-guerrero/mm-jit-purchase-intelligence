"""Feature 021 (FR-005 to FR-008): admin includes approver, buyer and viewer; the token keeps the roles the user holds."""

import pytest
from mmi_common.auth import DevIssuer, Principal, TokenValidator, effective_roles


@pytest.mark.parametrize(
    ("granted", "expected"),
    [
        (["admin"], {"admin", "approver", "buyer", "viewer"}),
        (["buyer"], {"buyer"}),
        (["approver"], {"approver"}),
        (["viewer"], {"viewer"}),
        (["buyer", "approver"], {"buyer", "approver"}),
        (["cost-writer"], {"cost-writer"}),          # a service identity's role is kept as it is
        ([], set()),
    ],
)
def test_effective_roles(granted, expected):
    assert effective_roles(granted) == frozenset(expected)


def test_a_principal_expands_its_roles_and_keeps_the_granted_ones():
    p = Principal(subject="u-1", roles=frozenset({"admin"}), auth_time=None)
    assert p.roles == {"admin", "approver", "buyer", "viewer"}
    assert p.granted_roles == {"admin"}


def test_the_validator_expands_roles_for_required_role_checks():
    issuer = DevIssuer()
    v = TokenValidator(issuer.issuer, "api://mmi-demo", issuer.public_key)
    token = issuer.issue("u-1", "api://mmi-demo", ["admin"])
    p = v.validate(token, required_roles=["buyer"])
    assert p.granted_roles == frozenset({"admin"})
    assert "approver" in p.roles


def test_a_viewer_still_lacks_buyer():
    issuer = DevIssuer()
    v = TokenValidator(issuer.issuer, "api://mmi-demo", issuer.public_key)
    with pytest.raises(Exception) as exc:
        v.validate(issuer.issue("u-2", "api://mmi-demo", ["viewer"]), required_roles=["buyer"])
    assert getattr(exc.value, "status", None) == 403
