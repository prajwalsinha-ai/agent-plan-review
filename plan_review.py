"""Command line for agent-plan-review.

The loop, end to end:

  python plan_review.py run --task "add export to CSV" --project . --mock
  python plan_review.py approve --dir review/
  python plan_review.py status --dir review/

`run` drafts the spec, sends it to the goldfish, and writes spec.md,
review.json and state.json into the output directory. Nothing is
approved by the tool. A human reads the findings, decides, and runs
`approve`. Until then `status` exits 1, so a build script or CI job
can refuse to implement an unapproved plan.
"""

import argparse
import json
import os
import sys
import time

from elephant import LLMElephant, MockElephant, read_context
from goldfish import LLMGoldfish, MockGoldfish, review_spec, verdict


def _write(path, content):
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _read_state(directory):
    path = os.path.join(directory, "state.json")
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _print_findings(findings):
    for f in findings:
        print("[%s] %s (%s)" % (f.severity.upper(), f.title, f.persona))
        print("    %s" % f.detail)


def cmd_run(args):
    elephant = MockElephant() if args.mock else LLMElephant()
    goldfish = MockGoldfish() if args.mock else LLMGoldfish()
    context = read_context(args.project) if args.project else ""
    spec = elephant.draft(args.task, context)
    findings = review_spec(spec, goldfish)
    result = verdict(findings)

    os.makedirs(args.out, exist_ok=True)
    _write(os.path.join(args.out, "spec.md"), spec)
    _write(os.path.join(args.out, "review.json"), json.dumps({
        "task": args.task,
        "verdict": result,
        "findings": [f.as_dict() for f in findings],
    }, indent=2))
    _write(os.path.join(args.out, "state.json"), json.dumps({
        "task": args.task,
        "verdict": result,
        "approved": False,
        "approved_by": None,
        "approved_at": None,
        "created_at": int(time.time()),
    }, indent=2))

    print(spec)
    print("--- goldfish review: %d findings" % len(findings))
    _print_findings(findings)
    print("--- verdict: %s" % result)
    if result == "revise":
        print("Fix the blockers, then run again. Do not implement yet.")
    else:
        print("A human can approve with: "
              "python plan_review.py approve --dir %s" % args.out)
    return 0


def cmd_review(args):
    goldfish = MockGoldfish() if args.mock else LLMGoldfish()
    with open(args.spec, encoding="utf-8") as f:
        spec = f.read()
    findings = review_spec(spec, goldfish)
    _print_findings(findings)
    print("--- verdict: %s (%d findings)"
          % (verdict(findings), len(findings)))
    return 0


def cmd_approve(args):
    state = _read_state(args.dir)
    if state is None:
        print("error: no state.json in %s, run first" % args.dir,
              file=sys.stderr)
        return 2
    if state["verdict"] == "revise" and not args.force:
        print("error: verdict is revise. Fix the findings and re-run, "
              "or approve anyway with --force if you accept the risk.",
              file=sys.stderr)
        return 1
    state["approved"] = True
    state["approved_by"] = args.by
    state["approved_at"] = int(time.time())
    _write(os.path.join(args.dir, "state.json"),
           json.dumps(state, indent=2))
    print("approved by %s: %s" % (args.by, state["task"]))
    return 0


def cmd_status(args):
    state = _read_state(args.dir)
    if state is None:
        print("error: no state.json in %s" % args.dir, file=sys.stderr)
        return 2
    print(json.dumps(state, indent=2))
    return 0 if state["approved"] else 1


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="agent-plan-review: elephant drafts, goldfish "
                    "review, human approves")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="draft a spec and review it")
    run.add_argument("--task", required=True)
    run.add_argument("--project", help="project dir for context")
    run.add_argument("--out", default="review")
    run.add_argument("--mock", action="store_true",
                     help="offline demo, no model calls")
    run.set_defaults(func=cmd_run)

    review = sub.add_parser("review", help="review an existing spec")
    review.add_argument("spec")
    review.add_argument("--mock", action="store_true")
    review.set_defaults(func=cmd_review)

    approve = sub.add_parser("approve", help="human approval gate")
    approve.add_argument("--dir", default="review")
    approve.add_argument("--by", default="human")
    approve.add_argument("--force", action="store_true",
                         help="approve despite a revise verdict")
    approve.set_defaults(func=cmd_approve)

    status = sub.add_parser("status", help="exit 0 only if approved")
    status.add_argument("--dir", default="review")
    status.set_defaults(func=cmd_status)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (RuntimeError, OSError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
