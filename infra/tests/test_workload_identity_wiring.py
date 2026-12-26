"""Feature 023 (ADR-027): every process knows its own identity, services accept each other, and a deployment checks both."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BICEP = ROOT / "infra" / "bicep"
MAIN = (BICEP / "main.bicep").read_text()
JOBS = (BICEP / "modules" / "serviceJobs.bicep").read_text()
DEPLOY = (ROOT / ".github" / "workflows" / "deploy.yml").read_text()
WORKLOAD_MODULES = {"containerApp.bicep", "containerAppJob.bicep"}


def test_both_workload_modules_name_the_identity_they_receive():
    for name in WORKLOAD_MODULES:
        text = (BICEP / "modules" / name).read_text()
        assert "name: last(split(identityId, '/'))" in text, name
        assert "env: concat([{ name: 'AZURE_CLIENT_ID', value: identity.properties.clientId }], env)" in text, name


def test_no_workload_is_created_outside_those_modules():
    creators = {p.name for p in BICEP.rglob("*.bicep") if re.search(r"^resource \w+ 'Microsoft\.App/(containerApps|jobs)@[^']+' = ", p.read_text(), re.M)}
    assert creators == WORKLOAD_MODULES


def _ids(block: str) -> set[str]:
    return set(re.findall(r"\bid[A-Z]\w+", block))


def test_each_identity_has_only_the_listed_grants():
    """FR-001: a new grant must be added here on purpose."""
    storage = MAIN.split("module storage ", 1)[1].split("\n}\n", 1)[0]
    line = {k: _ids(re.search(rf"{k}: (.*)", storage).group(1)) for k in ("rawWriterPrincipalIds", "rawReaderPrincipalIds", "seedPrincipalIds", "eventPrincipalIds")}
    assert line == {
        "rawWriterPrincipalIds": {"idConnector"},
        "rawReaderPrincipalIds": {"idInventory", "idProcurement"},
        "seedPrincipalIds": {"idForecast"},
        "eventPrincipalIds": {"idInventory", "idForecast", "idProcurement", "idCostWriter"},
    }
    queues = MAIN.split("module queueRoles ", 1)[1].split("\n}\n", 1)[0]
    both = {(i, r) for i in ("idInventory", "idForecast", "idProcurement", "idBff") for r in ("processor", "sender")}
    assert set(re.findall(r"principalId: (\w+)\.properties\.principalId, role: '(\w+)'", queues)) == both | {("idConnector", "sender")}
    grants = MAIN.split("var secretGrants = concat(", 1)[1].split("module secretAccess", 1)[0]
    assert {who for who, secret in re.findall(r"principalId: (\w+)\.properties\.principalId, secret: (\w+|'[^']+')", grants) if secret == "siwebReaderSecretName"} == {"idConnector"}
    assert "idWeb" not in storage + queues + grants


def test_the_migration_job_verifies_the_dependencies_with_the_own_queue():
    assert "alembic upgrade head && exec python -m mmi_common.preflight ${s.preflight}" in JOBS
    service_jobs = MAIN.split("var serviceJobs = [", 1)[1].split("\n]", 1)[0]
    asked = dict(re.findall(r"key: '(\w+)'.*?preflight: '([\w-]*)'", service_jobs))
    # the gateway uses neither queues nor Entra tokens: its secrets are platform references, which fail before the job starts
    assert asked == {"connector": "", "inventory": "inventory-in", "forecast": "forecast-in", "procurement": "procurement-in", "costwrite": ""}


def test_the_own_queue_is_the_one_each_service_consumes():
    for path, queue in (("inventory-service/src/projections/consumer.py", "inventory-in"), ("forecast-service/src/runs/consumer.py", "forecast-in"),
                        ("procurement-service/src/consumer.py", "procurement-in")):
        assert f'QUEUE = "{queue}"' in (ROOT / "services" / path).read_text()


def test_the_workflow_runs_every_migration_job_before_it_fails():
    step = DEPLOY.split("- name: Run database migrations and verify", 1)[1].split("- name: Show the public URL", 1)[0]
    loop, after = step.split("          done\n          if [ -n", 1)
    assert "exit 1" not in loop and 'failed="$failed $job"' in loop
    assert "exit 1" in after
    for call in ("job start", "job execution show"):          # the shell stops at a failing command unless its failure is handled
        assert re.search(rf"{call} [^)]*\)\s*(\\\s*)?\|\| ", loop), call


def test_the_called_services_receive_their_entra_audience_from_masked_values():
    for app, param in (("inventoryEnv", "inventoryApiClientId"), ("forecastEnv", "forecastApiClientId")):
        block = MAIN.split(f"var {app} = concat(", 1)[1].split("\n])", 1)[0]
        assert f"{{ name: 'MMI_ENTRA_AUDIENCE', value: {param} }}" in block
    assert MAIN.count("name: 'MMI_ENTRA_AUDIENCE'") == 2
    for param, secret in (("inventoryApiClientId", "INVENTORY_API_CLIENT_ID"), ("forecastApiClientId", "FORECAST_API_CLIENT_ID")):
        assert f"{secret}: ${{{{ secrets.{secret} }}}}" in DEPLOY and f'echo "{param}=${secret}"' in DEPLOY
        assert f"param {param} = '<" in (BICEP / "main.bicepparam.example").read_text()
