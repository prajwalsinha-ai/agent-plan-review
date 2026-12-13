"""The elephant: one context-rich session that drafts the spec.

It reads the project first (README, file tree, recent docs) and writes
a plan against what is actually there. It writes no code. The whole
point of the split is that the drafter is too close to the problem to
review its own work, so review is somebody else's job.
"""

import os

SPEC_SECTIONS = ["Goal", "Context", "Design", "Steps", "Risks",
                 "Open questions"]


def read_context(project_dir, max_chars=6000):
    """Collect the context an elephant would carry into the room."""
    parts = []
    for name in ("README.md", "readme.md", "docs/design.md",
                 "ARCHITECTURE.md"):
        path = os.path.join(project_dir, name)
        if os.path.exists(path):
            with open(path, encoding="utf-8", errors="ignore") as f:
                parts.append("## %s\n%s" % (name, f.read()[:3000]))
            break
    tree = []
    for root, dirs, files in os.walk(project_dir):
        dirs[:] = [d for d in dirs
                   if d not in (".git", "__pycache__", "node_modules")]
        depth = root[len(project_dir):].count(os.sep)
        if depth > 2:
            dirs[:] = []
            continue
        for name in sorted(files)[:20]:
            tree.append(os.path.relpath(os.path.join(root, name),
                                        project_dir))
    parts.append("## Files\n" + "\n".join(tree[:60]))
    return "\n\n".join(parts)[:max_chars]


class MockElephant:
    """Offline drafter. Writes a plausible spec with real gaps in it,
    the way a first draft usually has, so the goldfish have something
    honest to find."""

    name = "mock-elephant"

    def draft(self, task, context=""):
        return """# Spec: %s

## Goal
%s

## Context
Drafted against the current project layout. Existing modules are
reused where they fit instead of adding new ones.

## Design
Add the feature behind the existing entry point. Requests flow
through the current handler, get validated, and the result is stored
and returned to the caller. A background job handles anything slow.

## Steps
1. Add the new module and wire it into the entry point.
2. Store results in the existing database.
3. Add the background job for slow work.
4. Ship behind a flag, then remove the flag.

## Risks
The background job could fall behind under load.

## Open questions
None.
""" % (task.strip().rstrip("."), task.strip())


class LLMElephant:
    """Real drafter over any OpenAI-compatible API.

    Reads LLM_API_KEY, LLM_BASE_URL, LLM_MODEL from the environment.
    Free keys from Google AI Studio, Groq or OpenRouter all work.
    """

    name = "llm-elephant"

    def __init__(self, model=None):
        self.api_key = os.environ.get("LLM_API_KEY")
        if not self.api_key:
            raise RuntimeError(
                "LLM_API_KEY is not set. Get a free key from Google AI "
                "Studio, Groq or OpenRouter, or run with --mock.")
        self.base_url = os.environ.get(
            "LLM_BASE_URL", "https://api.openai.com/v1").rstrip("/")
        self.model = model or os.environ.get("LLM_MODEL", "gpt-4o-mini")

    def draft(self, task, context=""):
        from llm import chat
        prompt = (
            "You are the elephant: you hold the full project context "
            "and draft the specification. Write no code.\n\n"
            "Project context:\n%s\n\nTask: %s\n\n"
            "Write a spec with these sections: %s. Be concrete about "
            "design and steps. Name the risks you can see. List open "
            "questions instead of guessing."
            % (context or "(none provided)", task,
               ", ".join(SPEC_SECTIONS)))
        return chat(self.base_url, self.api_key, self.model, prompt)
