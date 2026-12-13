"""Tests for agent-plan-review. All offline, mock elephant and goldfish."""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from elephant import MockElephant, read_context
from goldfish import Finding, MockGoldfish, review_spec, verdict
from plan_review import main

REPO = os.path.dirname(os.path.abspath(__file__))


def test_mock_spec_has_gaps_goldfish_find():
    spec = MockElephant().draft("Add CSV export to the reports page")
    findings = review_spec(spec, MockGoldfish())
    titles = [f.title for f in findings]
    assert "No failure behaviour" in titles
    assert "No authentication or authorisation" in titles
    assert verdict(findings) == "revise"


def test_complete_spec_passes():
    spec = """# Spec: Add CSV export

## Goal
Export reports as CSV.

## Design
Authenticated users with the reports permission can request an
export. Rate limit 5 per hour per user, throttle beyond that.
Empty result sets return a header-only file, invalid ranges are
rejected. Duplicate requests are idempotent, keyed by request id,
so concurrency cannot create two files. Failures retry twice with
backoff, then surface an error to the user. Secrets stay in the
existing vault. Rollback is the feature flag. Logs and metrics on
every export, alert on failure rate. Tests cover empty, invalid
and duplicate cases. Cost is capped by a row limit and pagination.
Open questions: should exports expire after 7 days?
"""
    findings = review_spec(spec, MockGoldfish())
    assert verdict(findings) == "ready-for-approval"


def test_findings_ranked_blockers_first():
    spec = MockElephant().draft("Anything")
    findings = review_spec(spec, MockGoldfish())
    severities = [f.severity for f in findings]
    assert severities[0] == "blocker"
    assert severities == sorted(
        severities, key={"blocker": 0, "major": 1, "minor": 2}.get)


def test_verdict_rules():
    assert verdict([]) == "ready-for-approval"
    assert verdict([Finding("x", "blocker", "t", "d")]) == "revise"
    majors = [Finding("x", "major", "t%d" % i, "d") for i in range(3)]
    assert verdict(majors) == "revise"
    assert verdict(majors[:2]) == "ready-for-approval"


def test_read_context_includes_readme_and_files():
    context = read_context(REPO)
    assert "Files" in context
    assert "plan_review.py" in context


def test_cli_run_approve_gate(tmp_path, capsys):
    out = str(tmp_path / "review")
    assert main(["run", "--task", "Add CSV export", "--mock",
                 "--out", out]) == 0
    assert os.path.exists(os.path.join(out, "spec.md"))
    review = json.load(open(os.path.join(out, "review.json")))
    assert review["verdict"] == "revise"
    # Gate: not approved yet, and revise verdict blocks approval.
    assert main(["status", "--dir", out]) == 1
    assert main(["approve", "--dir", out]) == 1
    # A human can overrule, explicitly.
    assert main(["approve", "--dir", out, "--force",
                 "--by", "prajwal"]) == 0
    assert main(["status", "--dir", out]) == 0
    state = json.load(open(os.path.join(out, "state.json")))
    assert state["approved"] and state["approved_by"] == "prajwal"
