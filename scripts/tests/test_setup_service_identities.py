"""Feature 023 (T019, ADR-027): the owner's script creates two API applications and four role assignments, once. No cloud."""

import json

from fake_az import run

# A directory in one JSON file: applications by identifier, service principals by application, assignments by service principal.
DIRECTORY = """
import re
state = Path(__file__).with_name('directory.json')
d = json.loads(state.read_text()) if state.exists() else {'apps': {}, 'sps': {}, 'grants': []}
opt = lambda name: args[args.index(name) + 1]
if args[:3] == ['ad', 'app', 'list']: print(d['apps'].get(opt('--identifier-uri'), ''))
elif args[:3] == ['ad', 'app', 'create']:
    uri = opt('--identifier-uris'); d['apps'][uri] = 'client-' + uri.rsplit('/', 1)[1]; print(d['apps'][uri])
elif args[:3] == ['ad', 'app', 'show']: print('role-' + opt('--id'))
elif args[:3] == ['ad', 'sp', 'list']: print(d['sps'].get(re.search("'(.*)'", opt('--filter'))[1], ''))
elif args[:3] == ['ad', 'sp', 'create']: d['sps'][opt('--id')] = 'sp-' + opt('--id'); print('sp-' + opt('--id'))
elif args[:3] == ['ad', 'sp', 'update']: d['required'] = [*d.get('required', []), opt('--id')]
elif args[:3] == ['ad', 'sp', 'show']: print('true' if opt('--id') in d.get('required', []) else 'false')
elif args[:2] == ['identity', 'show']: print('principal-' + opt('--name'))
elif args[0] == 'rest' and opt('--method') == 'GET':
    who = re.search("principalId=='([^']+)'", opt('--query'))[1]; sp = opt('--url').split('/')[-2]
    print('x' if [who, sp] in d['grants'] else '')
elif args[0] == 'rest': body = json.loads(opt('--body')); d['grants'].append([body['principalId'], body['resourceId']])
else: sys.exit('unexpected call: ' + ' '.join(args[:3]))
state.write_text(json.dumps(d))
"""


def _writes(calls):
    return [c for c in calls if c[2:3] in (["create"], ["update"]) or (c[0] == "rest" and "POST" in c)]


def test_the_first_run_creates_everything_and_the_second_changes_nothing(tmp_path):
    done, calls = run(tmp_path, "setup-service-identities.sh", ["group", "id-synthetic"], DIRECTORY)
    assert done.returncode == 0, done.stderr
    created = [c for c in calls if c[:3] == ["ad", "app", "create"]]
    assert [c[c.index("--identifier-uris") + 1] for c in created] == ["api://mmi-inventory-service", "api://mmi-forecast-service"]
    assert all(c[c.index("--requested-access-token-version") + 1] == "2" and '"value":"viewer"' in c[c.index("--app-roles") + 1].replace(" ", "") for c in created)
    assert sum("appRoleAssignmentRequired=true" in c for c in calls) == 2
    grants = {(b["principalId"], b["resourceId"]) for b in (json.loads(c[c.index("--body") + 1]) for c in calls if "POST" in c)}
    assert grants == {("principal-id-synthetic-" + who, "sp-client-mmi-" + api) for who, api in
                      (("forecast", "inventory-service"), ("procurement", "inventory-service"), ("inventory", "forecast-service"), ("procurement", "forecast-service"))}
    assert "INVENTORY_API_CLIENT_ID=client-mmi-inventory-service" in done.stdout and "FORECAST_API_CLIENT_ID=client-mmi-forecast-service" in done.stdout
    assert not any("credential" in a or "password" in a for c in calls for a in c)

    before = len(calls)
    again, calls = run(tmp_path, "setup-service-identities.sh", ["group", "id-synthetic"], DIRECTORY)
    assert again.returncode == 0 and again.stdout == done.stdout and _writes(calls[before:]) == []


def test_wrong_usage_calls_nothing(tmp_path):
    done, calls = run(tmp_path, "setup-service-identities.sh", ["group"], DIRECTORY)
    assert done.returncode == 2 and calls == []
