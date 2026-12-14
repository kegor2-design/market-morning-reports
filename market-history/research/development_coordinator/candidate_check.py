"""Local one-shot check of a pinned direct child. No model or remote listener."""
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import time

if __name__ == "__main__":
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode):
        raise SystemExit("Use python3 -I -B -S from a trusted external installation")
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import agent_scope as scope
import coordinator as c
import external_regression_gate as gate
import feedback_loop as loop

GRANT = "candidate-check.json"
TEST = re.compile(r"market-history/research/universal_agent/tests/test_[A-Za-z0-9_]+\.py")


def check(execute=False):
    root = Path.cwd()
    admin = c.directory("--git-dir")
    common = c.directory("--git-common-dir")
    if (root != c.directory("--show-toplevel") or admin.parent != common / "worktrees"
            or (admin / "gitdir").read_text().rstrip("\n") != str(root / ".git")):
        raise ValueError("Registered linked worktree required")
    with c.locked_state() as state:
        if loop.bridge_worktree(state) or (state / loop.CHECKPOINT).exists():
            raise ValueError("Use a dedicated worktree without a model checkpoint")
        grant = scope.read_private_json(admin / GRANT)
        if not isinstance(grant, dict) or set(grant) != {
                "issue_url", "branch", "base", "head", "test", "expires_at"}:
            raise ValueError("Exact candidate grant required")
        head, base, branch, test, expiry = (grant[k] for k in
                                          ("head", "base", "branch", "test", "expires_at"))
        if (not all(isinstance(v, str) for k, v in grant.items() if k != "expires_at")
                or type(expiry) is not int or not time.time() < expiry <= time.time() + 3600
                or not re.fullmatch(c.ISSUE_URL, grant["issue_url"])
                or not all(re.fullmatch(c.SHA, v) for v in (base, head))
                or not TEST.fullmatch(test)):
            raise ValueError("Invalid or expired grant")
        before = c.snapshot()
        c.validate_checkout(before, branch)
        if before["head"] != head or c.git("rev-list", "--parents", "-1", head) != head + " " + base:
            raise ValueError("Expected an approved single-parent candidate")
        files = scope.read_scope(admin, grant["issue_url"], branch, base)
        scope.inspect_index(root)
        changes = scope.git_bytes(root, "diff", "--no-ext-diff", "--no-renames",
                                  "--name-only", "-z", base, head, "--")
        if test in files or sorted(changes.split(b"\0")[:-1]) != list(map(os.fsencode, files)):
            raise ValueError("Require exact changed files and an unchanged test")
        for name in files:
            old = scope.git_bytes(root, "ls-tree", base, "--", name).split()
            new = scope.git_bytes(root, "ls-tree", head, "--", name).split()
            if not old or old[:2] != new[:2]:
                raise ValueError("New files and mode changes prohibited")
        scope.source_modes(root, files + [test], head)
        c.git("diff", "--check", base, head, "--")
        runtime = c.verify_trusted_runtime(root, base, [Path(m.__file__) for m in
                                                       (scope, c, gate, loop)])
        record = dict(status="PREFLIGHT_ONLY", head=head, base=base, runtime=runtime,
                      grant_sha256=loop.bridge_digest(grant), files=files, test=test)
        marker = state / ("candidate-" + head + ".json")
        if marker.exists():
            raise ValueError("Candidate already attempted. Inspect private receipt.")
        if not execute:
            return record
        deadline = min(expiry, time.time() + 300)
        run = dict(worktree=str(root), branch=branch, head=head, allowed_files=files,
                   test_inputs=[test], deadline=deadline)
        result = {}
        record.update(status="INTERRUPTED_OR_PENDING")
        c.write_record(marker, record, exclusive=True)
        try:
            with TemporaryDirectory(dir=c.dispatch_scratch(root, common)) as temp:
                evidence = Path(temp)
                (evidence / "issue.json").write_text("{}")
                loop.sandboxed_test(state, run, evidence, result,
                                    ["/usr/bin/python3", "-B", "-S", "-m", "unittest",
                                     "discover", "-s", str(Path(test).parent), "-p", Path(test).name])
            receipt = result["test"]
            if (receipt["head"] != head or c.snapshot() != before or time.time() >= deadline
                    or scope.read_private_json(admin / GRANT) != grant
                    or scope.read_scope(admin, grant["issue_url"], branch, base) != files):
                raise ValueError("Candidate, approval or deadline changed")
            output = receipt["output_tail"]
            ok = (receipt["outcome"] == "passed" and receipt["returncode"] == 0
                  and re.search(r"^Ran [1-9][0-9]* tests? in ", output, re.M)
                  and output.rstrip().endswith("\nOK"))
            record.update(status="TESTED_NOT_REVIEWED" if ok else "TEST_UNVERIFIED")
        except Exception:
            record.update(status="BLOCKED")
            raise
        finally:
            c.write_record(marker, dict(record, evidence=result))
        return record


if __name__ == "__main__":
    if sys.argv[1:] not in (["--check"], ["--test"]):
        raise SystemExit("Choose --check or --test")
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"
    report = check(sys.argv[1] == "--test")
    print(json.dumps(report))
    sys.exit(int(report["status"] == "TEST_UNVERIFIED"))
