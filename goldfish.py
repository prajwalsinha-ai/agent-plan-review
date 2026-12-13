"""The goldfish: fresh reviewers who see only the spec.

Each persona gets the document and nothing else. No conversation, no
project history, no idea who wrote it. That is deliberate. A reviewer
who watched the design being argued into shape will defend it. One who
just walked in reads what is actually on the page, and the gaps a spec
leaves unstated are exactly what a new reader trips over.
"""

import json
import os
import re
from dataclasses import dataclass


@dataclass
class Finding:
    persona: str
    severity: str  # blocker, major, minor
    title: str
    detail: str

    def as_dict(self):
        return {"persona": self.persona, "severity": self.severity,
                "title": self.title, "detail": self.detail}


# What each persona checks for, and how bad it is when missing.
# (keywords that would cover it, severity, title, detail)
CHECKS = {
    "assumptions": [
        (["error", "fail", "retry", "timeout"], "blocker",
         "No failure behaviour",
         "The spec never says what happens when something fails. "
         "Every external call and background job needs a failure "
         "story before implementation starts."),
        (["existing", "reuse", "current"], "minor",
         "Reuse is asserted, not shown",
         "The spec says existing modules will be reused but does not "
         "name them. A reader cannot check the fit."),
        (["open question"], "major",
         "Open questions closed too early",
         "A first draft with no open questions usually means the "
         "hard parts were not looked at yet."),
    ],
    "edge-cases": [
        (["empty", "null", "missing", "invalid"], "major",
         "Empty and invalid input not covered",
         "Nothing says what happens with empty, missing or malformed "
         "input. That is where production bugs live."),
        (["concurren", "race", "duplicate", "idempoten"], "major",
         "Concurrency and duplicates ignored",
         "Two requests at once, or the same request twice, are not "
         "addressed. Background jobs make this likely, not rare."),
        (["limit", "pagination", "batch", "size"], "minor",
         "No size limits",
         "No limits on input size or result count. Unbounded work "
         "finds its bound in production."),
    ],
    "security": [
        (["auth", "permission", "token", "login"], "blocker",
         "No authentication or authorisation",
         "The spec does not say who may use this or how that is "
         "checked. Adding auth after the design hardens is how "
         "holes get left."),
        (["rate limit", "throttle", "quota"], "major",
         "No rate limiting",
         "Nothing stops one caller from flooding the feature or "
         "the background job behind it."),
        (["secret", "credential", "api key"], "minor",
         "Secrets handling unstated",
         "If this touches credentials, the spec should say where "
         "they live and who can read them."),
    ],
    "operations": [
        (["rollback", "revert", "flag"], "major",
         "Rollback is hand-waved",
         "Shipping behind a flag is mentioned, but what happens "
         "when the flag has to go off mid-incident is not."),
        (["log", "metric", "alert", "monitor", "trace"], "major",
         "No observability",
         "No logging, metrics or alerts. When this breaks at 2am, "
         "nobody will be able to see why."),
        (["test", "verify", "acceptance"], "major",
         "No testing plan",
         "The steps end at shipping. Nothing says how anyone will "
         "know the feature works, or keep knowing after changes."),
        (["cost", "budget", "price", "token"], "minor",
         "Cost not estimated",
         "Background jobs and model calls cost money per run. The "
         "spec should put a rough number on it."),
    ],
}

PERSONAS = list(CHECKS)


class MockGoldfish:
    """Offline reviewer. Checks the spec text for the things each
    persona is responsible for. Deterministic, no model calls."""

    name = "mock-goldfish"

    def review(self, spec, persona):
        text = spec.lower()
        findings = []
        for keywords, severity, title, detail in CHECKS[persona]:
            if title == "Open questions closed too early":
                # Only a finding when the section exists and is empty
                # of actual questions.
                section = re.search(
                    r"open questions\s*\n(.*?)(?:\n#|\Z)", text, re.S)
                if section and "?" not in section.group(1):
                    findings.append(Finding(persona, severity, title,
                                            detail))
                continue
            if not any(k in text for k in keywords):
                findings.append(Finding(persona, severity, title,
                                        detail))
        return findings


class LLMGoldfish:
    """Real reviewer. One fresh model call per persona, spec only."""

    name = "llm-goldfish"

    def __init__(self, model=None):
        self.api_key = os.environ.get("LLM_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "LLM_API_KEY is not set. Get a free key from Google AI "
                "Studio, Groq or OpenRouter, or run with --mock.")
        self.base_url = os.environ.get(
            "LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")

    def review(self, spec, persona):
        from llm import chat
        prompt = (
            "You are a goldfish reviewer with no context beyond this "
            "specification. Your angle is %s. Find gaps, unstated "
            "assumptions and risks. Do not praise. Reply with JSON "
            "only: a list of {\"severity\": \"blocker|major|minor\", "
            "\"title\": \"...\", \"detail\": \"...\"}.\n\nSpec:\n%s"
            % (persona, spec))
        raw = chat(self.base_url, self.api_key, self.model, prompt)
        match = re.search(r"\[.*\]", raw, re.S)
        if not match:
            return []
        findings = []
        for item in json.loads(match.group(0)):
            severity = item.get("severity", "minor")
            if severity not in ("blocker", "major", "minor"):
                severity = "minor"
            findings.append(Finding(persona, severity,
                                    item.get("title", "Untitled"),
                                    item.get("detail", "")))
        return findings


def review_spec(spec, goldfish, personas=None):
    """Run every persona over the spec, dedupe, rank by severity."""
    findings = []
    seen = set()
    for persona in personas or PERSONAS:
        for finding in goldfish.review(spec, persona):
            key = finding.title.lower()
            if key not in seen:
                seen.add(key)
                findings.append(finding)
    order = {"blocker": 0, "major": 1, "minor": 2}
    findings.sort(key=lambda f: order[f.severity])
    return findings


def verdict(findings):
    """Blockers mean revise. Majors mean revise unless a human
    overrules. Clean or minors only can go to approval."""
    blockers = sum(1 for f in findings if f.severity == "blocker")
    majors = sum(1 for f in findings if f.severity == "major")
    if blockers:
        return "revise"
    if majors >= 3:
        return "revise"
    return "ready-for-approval"
