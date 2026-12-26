"""T143: Test that every failure class has an alert rule and evaluation windows total <= 1 hour (SC-013)."""

import re
from pathlib import Path

ALERTS_BICEP = Path(__file__).resolve().parents[1] / "bicep" / "modules" / "alerts.bicep"


def test_alerts_bicep_exists_and_contains_action_group():
    assert ALERTS_BICEP.exists()
    content = ALERTS_BICEP.read_text()
    assert "Microsoft.Insights/actionGroups" in content
    assert "Microsoft.Insights/scheduledQueryRules" in content


def test_every_failure_class_has_alert_rule():
    content = ALERTS_BICEP.read_text()

    required_classes = [
        "sync-failed",
        "quota-denied",
        "allowlist-refused",
        "queue-poison",
        "cost-write-failed",
        "auth-denials",
        "unmatched-writes",
        "suspicious-approvals",
        "import-failed",
        "upload-rejected",
        "role-mirror-lag",
        "admin-alert-opened",
        "worker-failed",
    ]

    for failure_class in required_classes:
        assert f"key: '{failure_class}'" in content, f"Missing alert rule for failure class: {failure_class}"


def test_rule_evaluation_frequency_and_window_size_bounded():
    content = ALERTS_BICEP.read_text()

    # Find all evaluationFrequency and windowSize entries inside the rules array
    rule_blocks = re.findall(r"\{\s*key:\s*'([^']+)'(?:.|\n)+?evaluationFrequency:\s*'([^']+)'\s*windowSize:\s*'([^']+)'", content)
    assert len(rule_blocks) >= 11

    # All failure alert rules must evaluate within <= 1 hour (PT5M, PT15M, PT30M, PT1H)
    valid_durations = {"PT5M", "PT10M", "PT15M", "PT30M", "PT1H"}
    for key, eval_freq, win_size in rule_blocks:
        assert eval_freq in valid_durations, f"Rule {key} evaluationFrequency {eval_freq} exceeds 1 hour"
        assert win_size in valid_durations, f"Rule {key} windowSize {win_size} exceeds 1 hour"


def _rule(key):
    return ALERTS_BICEP.read_text().split(f"key: '{key}'", 1)[1].split("\n  }", 1)[0]


def test_every_window_is_one_azure_accepts():
    """Feature 023 (R4): a 36-hour window made the whole alert deployment fail."""
    accepted = {"PT5M", "PT10M", "PT15M", "PT30M", "PT45M", "PT1H", "PT2H", "PT3H", "PT4H", "PT5H", "PT6H", "P1D", "P2D"}
    windows = re.findall(r"windowSize: '([^']+)'", ALERTS_BICEP.read_text())
    assert windows and set(windows) <= accepted


def test_the_stale_rule_looks_back_thirty_hours():
    stale = ALERTS_BICEP.read_text().split("resource staleRule", 1)[1]
    assert "param staleAfterHours int = 30" in ALERTS_BICEP.read_text()
    assert "TimeGenerated > ago(${staleAfterHours}h)" in stale and "windowSize: 'P2D'" in stale


def test_no_query_needs_a_column_that_may_not_exist_yet():
    text = ALERTS_BICEP.read_text()
    assert text.count("ContainerJobName_s") == text.count('column_ifexists("ContainerJobName_s", "")') > 0


def test_a_processing_step_that_keeps_failing_alerts_by_process():
    rule = _rule("worker-failed")
    assert "WORKER_FAILED" in rule and "threshold: 2" in rule and "splitBy: 'job'" in rule and "windowSize: 'PT1H'" in rule


def test_a_repeated_cause_sends_one_message_a_day():
    text = ALERTS_BICEP.read_text()
    assert "daily: true" in _rule("sync-failed") and "splitBy: 'reason'" in _rule("sync-failed") and "daily: true" in _rule("worker-failed")
    loop, stale = text.split("resource logRules", 1)[1].split("resource staleRule", 1)
    assert "autoMitigate: !(r.?daily ?? false)" in loop and "muteActionsDuration: (r.?daily ?? false) ? 'P1D' : null" in loop
    assert "autoMitigate: false" in stale and "muteActionsDuration: 'P1D'" in stale


def test_messages_carry_no_log_text():
    """FR-014: the common alert schema sends the query and the split values, so a query never projects the log line."""
    text = ALERTS_BICEP.read_text()
    assert not re.search(r"\bproject\b[^']*Log_s", text) and "splitBy: 'Log_s'" not in text and "customProperties" not in text


def test_new_rules_watch_the_markers_the_services_log():
    """T153: the markers are emitted by forecast-service (IMPORT_FAILED, UPLOAD_REJECTED) and api-bff (ROLE_MIRROR_LAG)."""
    content = ALERTS_BICEP.read_text()
    root = ALERTS_BICEP.parents[3]
    emitters = {"IMPORT_FAILED": "services/forecast-service/src/seeds/jobs.py", "UPLOAD_REJECTED": "services/forecast-service/src/imports_api.py",
                "ROLE_MIRROR_LAG": "services/api-bff/src/worker.py"}
    for marker, source in emitters.items():
        assert marker in content, marker
        assert marker in (root / source).read_text(), f"{source} does not log {marker}"


def test_a_planned_quota_pause_does_not_alert_and_the_schedule_is_hourly():
    """Feature 022 (T056): hourly runs pause on the shared budget by design; only a run that made no request alerts."""
    block = ALERTS_BICEP.read_text().split("key: 'quota-denied'", 1)[1].split("\n  }", 1)[0]
    assert "QUOTA_DENIED" in block and "where used == 0" in block
    main = (ALERTS_BICEP.parents[1] / "main.bicep").read_text()
    assert "param connectorCron string = '0 23,0-4 * * *'" in main
    assert "{ name: 'MMI_SIWEB_REQUESTS_PER_HOUR', value: deployCostWriter || deployContacts ? '450' : '500' }" in main
    root = ALERTS_BICEP.parents[3]
    assert 'QUOTA_DENIED kind=%s requests=%s' in (root / "services/siweb-connector/src/job.py").read_text()
