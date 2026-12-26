"""Feature 023: each service signs in to the database as its own identity, in its own schema, replacing its own role."""

import re
from pathlib import Path

MAIN = (Path(__file__).resolve().parents[1] / "bicep" / "main.bicep").read_text()
SERVICES = {  # key -> (switch, identity, schema, role); specs/023-entra-db-auth/data-model.md
    "connector": ("onConnector", "idConnector", "integration", "integration_svc"),
    "inventory": ("onInventory", "idInventory", "inventory", "inventory_svc"),
    "forecast": ("onForecast", "idForecast", "forecasting", "forecasting_svc"),
    "procurement": ("onProcurement", "idProcurement", "procurement", "procurement_svc"),
    "bff": ("onBff", "idBff", "bff", "bff_svc"),
    "costwrite": ("onCostwrite", "idCostWriter", "costwrite", "costwrite_svc"),
}


def test_each_service_gets_its_own_identity_schema_and_role():
    for key, (switch, identity, schema, role) in SERVICES.items():
        assert f"var {switch} = contains(dbIdentity, '{key}')" in MAIN, key
        assert f"dbEnv({switch}, postgresHost, {identity}.name, {identity}.properties.clientId, '{schema}', '{role}')" in MAIN, key
    assert MAIN.count("= dbEnv(") == len(SERVICES)
    assert "var dbIdentity = split(replace(dbIdentityServices, ' ', ''), ',')" in MAIN   # "forecast, inventory" switches both


def test_the_password_secret_is_wired_only_behind_the_same_services_switch():
    by_key = {key: (switch, identity) for key, (switch, identity, _, _) in SERVICES.items()}
    calls = re.findall(r"dbSecret\((\w+), vaultUri, dbUrlPrefix, '(\w+)', (\w+)\.id\)", MAIN)
    assert len(calls) == MAIN.count("dbSecret(") - 1 and calls   # every use, minus the definition
    assert all(by_key[key] == (switch, identity) for switch, key, identity in calls)
    grants = re.findall(r"(\S.*)\[\{ principalId: (\w+)\.properties\.principalId, secret: '\$\{dbUrlPrefix\}-(\w+)' \}\]", MAIN)
    assert {key for _, _, key in grants} == set(SERVICES) and len(grants) == len(SERVICES)
    for guard, identity, key in grants:
        switch, expected = by_key[key]
        assert identity == expected and (f"{switch} ? [] :" in guard or f"!{switch} ?" in guard), key
    assert MAIN.count("'${dbUrlPrefix}-") == len(SERVICES) + 1   # the six grants and the cost-writer module parameter
    assert MAIN.count("MMI_DATABASE_URL") == 1                    # only inside dbEnv(), for a service not switched yet


def test_no_real_identifier_is_written_into_the_template():
    assert not re.search(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|postgres\.database\.azure\.com", MAIN)
