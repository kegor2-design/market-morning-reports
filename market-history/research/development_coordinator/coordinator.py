"""Phase 1 GitHub handoff and revision gate. Run from the dedicated worktree."""

import argparse
import json
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from pathlib import Path

REPOSITORY = "kegor2-design/market-morning-reports"
ISSUE_URL = rf"https://github\.com/{REPOSITORY}/issues/([1-9][0-9]*)"
RESEARCH_BRANCH = r"research/[a-zA-Z0-9][a-zA-Z0-9._/-]*"
SHA = r"[0-9a-f]{40}"


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def checked_out(branch):
    if not re.fullmatch(RESEARCH_BRANCH, branch):
        raise ValueError("Use a dedicated research branch.")
    if git("branch", "--show-current") != branch:
        raise ValueError("Check out the expected branch in the dedicated worktree.")
    if git("status", "--porcelain", "--untracked-files=normal"):
        raise ValueError("Commit the candidate and use a clean worktree.")
    return git("rev-parse", "HEAD")


def task_packet(issue, branch, base):
    if not re.fullmatch(ISSUE_URL, issue["url"]) or issue["state"] != "OPEN":
        raise ValueError("Expected an open issue in the configured repository.")
    if not re.fullmatch(SHA, base):
        raise ValueError("Expected a full base commit SHA.")
    if checked_out(branch) != base:
        raise ValueError("Start the pilot on the pinned base commit.")
    return f"""# Development task

Issue: {issue["url"]}
Work branch: {branch}
Pinned initial commit: {base}

Work only in the designated research worktree. Preserve checkpoints.
Do not use paid APIs, modify production DB/services, or merge.
Describe your implementation, run the operator-approved tests, and report
the commit SHA, results, and any blocked checks.

The following is the issue specification. The boundaries above apply to it.

Title: {issue["title"]}

{issue["body"]}
"""


def test_candidate(branch, command):
    head = checked_out(branch)
    result = subprocess.run(command, check=False, timeout=300)
    if checked_out(branch) != head:
        raise ValueError("The worktree changed during verification.")
    return {"branch": branch, "head": head, "argv": command,
            "returncode": result.returncode}


def review_candidate(issue_url, branch, base, evidence, decision, notes):
    if not re.fullmatch(ISSUE_URL, issue_url):
        raise ValueError("Expected a GitHub issue URL in the configured repository.")
    if not re.fullmatch(SHA, base):
        raise ValueError("Expected a full base commit SHA.")
    head = checked_out(branch)
    if head == base or subprocess.run(
        ["git", "merge-base", "--is-ancestor", base, head], check=False
    ).returncode:
        raise ValueError("Expected a candidate commit descended from the pinned base.")
    if evidence["head"] != head or evidence["branch"] != branch:
        raise ValueError("Test evidence is stale. Test the current candidate again.")
    if not notes.strip():
        raise ValueError("Include the review finding or rationale.")
    if decision == "accept" and evidence["returncode"] != 0:
        raise ValueError("Fix failed tests before accepting the candidate.")
    label = {"accept": "Ready for draft PR", "revise": "Revision requested"}[decision]
    return (
        f"## {label}\n\nIssue: {issue_url}\n\n"
        f"Branch: `{branch}`\n\nBase: `{base}`\n\nCandidate: `{head}`\n\n"
        f"Local test exit code: {evidence['returncode']}\n\n"
        f"Test argv: `{json.dumps(evidence['argv'])}`\n\n{notes.strip()}\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    packet = commands.add_parser("packet")
    packet.add_argument("issue", type=Path)
    packet.add_argument("branch")
    packet.add_argument("base")
    test = commands.add_parser("test")
    test.add_argument("branch")
    test.add_argument("evidence", type=Path)
    test.add_argument("command", nargs=argparse.REMAINDER)
    review = commands.add_parser("review")
    review.add_argument("issue_url")
    review.add_argument("branch")
    review.add_argument("base")
    review.add_argument("evidence", type=Path)
    review.add_argument("decision", choices=["revise", "accept"])
    review.add_argument("notes")
    args = parser.parse_args()

    try:
        if args.action == "packet":
            print(task_packet(json.loads(args.issue.read_text()), args.branch, args.base), end="")
        elif args.action == "test":
            command = args.command[1:] if args.command[:1] == ["--"] else args.command
            if not command:
                raise ValueError("Supply an operator-selected test command.")
            if args.evidence.resolve().is_relative_to(Path(git("rev-parse", "--show-toplevel"))):
                raise ValueError("Keep evidence outside the worktree.")
            if args.evidence.exists():
                raise ValueError("Use a new evidence path for each test run.")
            evidence = test_candidate(args.branch, command)
            with TemporaryDirectory(dir=args.evidence.parent) as staging:
                staged = Path(staging) / "evidence.json"
                staged.write_text(json.dumps(evidence, indent=2) + "\n")
                args.evidence.hardlink_to(staged)
            return evidence["returncode"] if evidence["returncode"] >= 0 else 1
        else:
            print(review_candidate(
                args.issue_url, args.branch, args.base,
                json.loads(args.evidence.read_text()), args.decision, args.notes,
            ), end="")
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
        parser.exit(1, f"{error}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
