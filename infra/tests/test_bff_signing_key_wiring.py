"""Feature 021 (ADR-025): only the gateway can read the signing key; every token-checking service gets the public key."""

import re
from pathlib import Path

INFRA = Path(__file__).resolve().parents[1]
MAIN = (INFRA / "bicep" / "main.bicep").read_text()


def _grants() -> list[tuple[str, str]]:
    block = MAIN.split("var secretGrants = concat(", 1)[1].split("module secretAccess", 1)[0]
    return re.findall(r"principalId:\s*(id\w+)\.properties\.principalId,\s*secret:\s*([\w$'{}\-]+)", block)


def test_only_the_gateway_identity_reads_the_private_key():
    readers = {who for who, secret in _grants() if secret == "bffSigningKeySecretName"}
    assert readers == {"idBff"}


def test_each_token_checking_service_reads_the_public_key():
    readers = {who for who, secret in _grants() if secret == "bffSigningPubSecretName"}
    assert readers == {"idInventory", "idForecast", "idProcurement"}


def test_the_gateway_signs_and_the_services_trust_it():
    bff = MAIN.split("var bffEnv = concat(", 1)[1].split("])", 1)[0]
    assert "MMI_BFF_SIGNING_KEY', secretRef: 'bff-signing-key'" in bff and "MMI_USER_ISSUER'" in bff
    for app in ("inventoryApp", "forecastApp", "procurementApp"):
        block = MAIN.split(f"module {app} ", 1)[1].split("\nmodule ", 1)[0]
        assert "userTokenEnv" in block and "userTokenSecrets(" in block, app


def test_no_key_material_is_committed():
    for path in INFRA.rglob("*"):
        if path.is_file() and path.suffix in {".bicep", ".bicepparam", ".example", ".json", ".yaml", ".yml"}:
            assert "PRIVATE KEY" not in path.read_text(errors="ignore"), path
    script = (INFRA.parent / "scripts" / "setup-bff-signing-key.sh").read_text()
    assert "umask 077" in script and "trap" in script
