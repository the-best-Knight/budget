"""Supply chain: every action pinned to a commit, workflows start read-only, the update script
checks the signature before it restarts anything, and the ruleset needs the right checks."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


def test_every_action_is_pinned_to_a_commit():
    for wf in WORKFLOWS:
        for line in wf.read_text().splitlines():
            m = re.search(r"uses:\s*([^\s#]+)", line)
            if m and not m.group(1).startswith("./"):
                assert re.search(r"@[0-9a-f]{40}$", m.group(1)), f"{wf.name}: {m.group(1)} isn't pinned to a commit"


def test_every_workflow_starts_read_only():
    for wf in WORKFLOWS:
        top = wf.read_text().split("\njobs:")[0]
        assert re.search(r"^permissions:\s*(read-all|\n\s+contents:\s*read)", top, re.M), wf.name


def test_scorecard_runs():
    sc = (ROOT / ".github" / "workflows" / "scorecard.yml").read_text()
    assert "ossf/scorecard-action@" in sc and "permissions: read-all" in sc and "persist-credentials: false" in sc


def test_the_update_script_checks_the_signature_before_restarting():
    s = (ROOT / "scripts" / "budget-update.sh").read_text()
    verify, up = s.index(" verify "), s.index("up -d")
    assert verify < up and "exit 1" in s[verify:up]
    assert "certificate-identity-regexp" in s
    assert "ISSUER='https://token.actions.githubusercontent.com'" in s.splitlines()   # the whole line, so it's GitHub's issuer exactly


def test_the_ruleset_needs_tests_codeql_and_the_secret_scan():
    rs = json.loads((ROOT / "docs" / "main-ruleset.json").read_text())
    checks = {c["context"] for r in rs["rules"] if r["type"] == "required_status_checks"
              for c in r["parameters"]["required_status_checks"]}
    assert {"test", "analyze (python)", "analyze (javascript-typescript)", "gitleaks"} <= checks
    assert {"deletion", "non_fast_forward"} <= {r["type"] for r in rs["rules"]}
