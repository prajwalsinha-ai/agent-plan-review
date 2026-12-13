# agent-plan-review

Most bad code starts as a bad plan that nobody questioned. The agent that wrote the plan is the worst person to review it, because it already believes its own assumptions. This tool splits the two jobs.

An elephant agent holds the project context and drafts the specification. Goldfish agents then review that spec with no context at all: they never saw the conversation, they do not know who wrote it, they only read what is on the page. A human reads the findings and approves, or sends it back. Nothing gets implemented before that approval.

The idea is borrowed from Google's Elephant-Goldfish Model, which they open-sourced in 2026. This is a small, independent implementation of the same split: a CLI you can run anywhere, plus the two skills if you would rather run it inside your coding agent.

## How it works

The elephant reads your project first, the README and file tree, then drafts a spec with six sections: Goal, Context, Design, Steps, Risks, Open questions. It writes no code.

Four goldfish personas then read only the spec:

- assumptions: what the spec takes for granted, and what happens when things fail
- edge cases: empty input, invalid input, duplicates, concurrency, size limits
- security: who may use this, how that is checked, rate limiting, secrets
- operations: rollback, logging, metrics, testing, cost

Findings come back ranked blocker, major, minor. Any blocker means the verdict is revise. Three or more majors also means revise. Only a clean spec reaches ready-for-approval, and even then the tool does not approve anything. You do, explicitly, and the approval is recorded with your name and a timestamp. The status command exits non-zero until then, so a build script can refuse to implement an unapproved plan.

## Usage

Offline demo, no model calls. The mock elephant writes a plausible first draft with the usual gaps, and the mock goldfish find them:

```bash
python plan_review.py run --task "Add CSV export to the reports page" --mock
```

That produces 11 findings, including two blockers: the spec says nothing about failure behaviour, and nothing about who is allowed to use the feature. Verdict: revise.

With a real model, any OpenAI-compatible endpoint works. Free keys from Google AI Studio, Groq or OpenRouter are enough:

```bash
export LLM_API_KEY=...
python plan_review.py run --task "Add CSV export" --project .
```

Each goldfish persona is a separate fresh model call with only the spec in the prompt. That separation is the whole point, so do not merge them into one call to save tokens.

Review a spec you already have:

```bash
python plan_review.py review spec.md --mock
```

Approve after reading the findings:

```bash
python plan_review.py approve --dir review --by prajwal
python plan_review.py status --dir review
```

Approving a spec whose verdict is revise is refused unless you pass --force. Sometimes you accept a risk knowingly. The tool just makes you say so out loud.

## Skills

If you use Claude Code, the same workflow ships as two skills, elephant and goldfish-review:

```bash
/plugin marketplace add prajwalsinha-ai/agent-plan-review
/plugin install agent-plan-review@agent-plan-review
```

The elephant skill drafts and stops. The goldfish skill reviews with fresh eyes and is forbidden from praising or rewriting. Run them in separate sessions; a goldfish that watched the elephant work is just another elephant.

## Files

- elephant.py: context reading and spec drafting, mock and LLM versions
- goldfish.py: the four reviewer personas, findings, verdict rules
- plan_review.py: the CLI and the approval gate
- llm.py: a small OpenAI-compatible client, standard library only
- skills/: the elephant and goldfish-review skills

## Limits

The mock goldfish check for coverage, not correctness. A spec can mention authentication and still design it badly; the mock will not catch that, the LLM reviewers might. Findings are only as good as the spec is honest. And a review is not a test suite: an approved plan can still produce broken code, it just cannot produce code nobody thought about.

## Tests

```bash
python -m pytest test_plan_review.py -v
```

Six tests, all offline: the mock spec gets caught, a complete spec passes, findings rank blockers first, and the approval gate refuses until a human overrules it.
