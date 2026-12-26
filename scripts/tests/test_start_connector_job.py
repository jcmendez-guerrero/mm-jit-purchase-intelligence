"""Feature 023 (T012): starting the check or a collection by hand changes only the command. Synthetic names, no cloud."""

import json

import pytest
from fake_az import run

CONTAINER = {"name": "job", "image": "registry.example.invalid/x@sha256:0", "command": ["python", "-m", "job", "all"], "args": None,
             "env": [{"name": "A", "value": "1"}, {"name": "MMI_DATABASE_URL", "secretRef": "db-url"}], "resources": {"cpu": 0.5, "memory": "1Gi", "ephemeralStorage": "2Gi"}}


def answer(tmp_path, running="0"):
    started = tmp_path / "started.json"
    return started, f"""
if args[:4] == ['containerapp', 'job', 'execution', 'list']: print({running!r})
elif args[:3] == ['containerapp', 'job', 'show']: print({json.dumps(json.dumps(CONTAINER))})
elif args[:3] == ['containerapp', 'job', 'start']:
    Path({str(started)!r}).write_text(Path(args[args.index('--yaml') + 1]).read_text()); print('execution-1')
else: sys.exit('unexpected call')
"""


@pytest.mark.parametrize(("args", "command", "extra"), [
    (["check"], ["check"], []),
    (["accept", "lots"], ["check", "--accept", "lots"], []),
    (["sync"], ["all"], [{"name": "MMI_IGNORE_NIGHT_WINDOW", "value": "1"}]),
])
def test_only_the_command_changes(tmp_path, args, command, extra):
    started, fake = answer(tmp_path)
    done, _ = run(tmp_path, "start-connector-job.sh", ["group", "job", *args], fake)
    assert done.returncode == 0, done.stderr
    (sent,) = json.loads(started.read_text())["containers"]
    assert sent["command"] == ["python", "-m", "job", *command] and "args" not in sent
    assert sent["image"] == CONTAINER["image"] and sent["env"] == CONTAINER["env"] + extra and sent["resources"] == {"cpu": 0.5, "memory": "1Gi"}


def test_nothing_starts_while_an_execution_is_running(tmp_path):
    started, fake = answer(tmp_path, running="1")
    done, _ = run(tmp_path, "start-connector-job.sh", ["group", "job", "sync"], fake)
    assert done.returncode == 3 and not started.exists()


@pytest.mark.parametrize("args", [[], ["group", "job"], ["group", "job", "delete"], ["group", "job", "accept"], ["group", "job", "check", "extra"]])
def test_wrong_usage_starts_nothing(tmp_path, args):
    done, calls = run(tmp_path, "start-connector-job.sh", args, "")
    assert done.returncode == 2 and calls == []
