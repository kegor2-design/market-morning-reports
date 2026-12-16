"""Local only. Load from a trusted installation outside the candidate.
The operator provisions both grants separately in a trusted linked worktree.
No listener, model invocation or automatic resume.
"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import agent_scope
import coordinator
import external_regression_gate
import feedback_loop
from development_bridge_adapter import validate

GRANT = feedback_loop.BRIDGE_GRANT


def stage(raw):
    """Create one Coordinator checkpoint from a private operator-selected request."""
    request = json.loads(raw, object_pairs_hook=agent_scope.unique_object)
    validate(request)
    root = Path.cwd()
    admin = coordinator.directory("--git-dir")
    if (root != coordinator.directory("--show-toplevel")
            or admin.parent != coordinator.directory("--git-common-dir") / "worktrees"
            or (admin / "gitdir").read_text().rstrip("\n") != str(root / ".git")):
        raise ValueError("Expected a registered operator worktree")
    with coordinator.locked_state() as state:
        checkpoint = state / feedback_loop.CHECKPOINT
        if checkpoint.exists() or (state / feedback_loop.BRIDGE_LEASE).exists():
            raise ValueError("Existing checkpoint or Bridge lease")
        # Private grant includes the independently captured Issue and exact budgets.
        grant = agent_scope.read_private_json(admin / GRANT)
        binding = validate(grant)["approval_binding"]
        if grant != request or grant["allowed_files"] != binding["allowed_files"]:
            raise ValueError("Request differs from operator grant")
        paths = agent_scope.read_scope(admin, binding["issue_url"], grant["branch"], grant["base_sha"])
        if paths != binding["allowed_files"]:
            raise ValueError("Independent scope mismatch")
        hashes = coordinator.verify_trusted_runtime(
            root, grant["base_sha"], [Path(m.__file__) for m in
                                     (agent_scope, coordinator, feedback_loop, external_regression_gate)])
        with TemporaryDirectory() as tmp:
            issue = Path(tmp) / "issue.json"
            coordinator.write_record(issue, grant["issue"], exclusive=True)
            args = SimpleNamespace(issue=issue, branch=grant["branch"], base=grant["base_sha"],
                                   worktree=root, test_argv=grant["test_argv"], timeout=grant["max_seconds"],
                                   max_calls=grant["max_calls"], inputs=[], workflow_check=[],
                                   approval_profile="agent", evidence_dir=None)
            run = feedback_loop.start(args)
        if run["allowed_files"] != paths:
            raise ValueError("Scope changed during preparation")
        digest = feedback_loop.bridge_digest(grant)
        run["bridge"] = {"grant_sha256": digest, "runtime": hashes, "max_seconds": grant["max_seconds"]}
        coordinator.write_record(state / feedback_loop.BRIDGE_LEASE,
                                 feedback_loop.bridge_lease(run), exclusive=True)
        coordinator.write_record(checkpoint, run, exclusive=True)
        return {"status": "STAGED", "run_id": run["run_id"], "grant_sha256": digest}
