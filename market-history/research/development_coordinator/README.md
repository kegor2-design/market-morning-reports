# Development Coordinator Phase 1

Use a GitHub Issue as the work specification, Codex as the implementer, and
ChatGPT as the reviewer. Tests and review messages refer to a specific Git
commit. The operator starts Codex and posts messages in Phase 1.

## Local verification

From the repository root, with Python 3.10+ and Git installed:

```bash
python -m unittest discover -s market-history/research/development_coordinator -v
```

The integration test uses an isolated Git repository and an Issue JSON fixture.
It checks a failing candidate, a revision request, stale evidence rejection,
and a corrected candidate that can proceed to draft PR.

## Run a connected pilot

Use an authenticated GitHub identity with Issues, Contents, and Pull Requests
write access to the target repository. Configure a ChatGPT-authenticated
Codex Cloud environment for this repository. Check the connection with
`codex cloud list --env "$cloud_env" --limit 1 --json`. An HTTP 401 or missing
environment blocks dispatch. The CLI's local login status alone does not
verify access to Codex Cloud. Confirm plan-based usage before submitting
the task and keep the pilot outside production environments.

Prepare a small research-only Issue with explicit acceptance criteria.
Use a fresh worktree based on the research branch containing the coordinator.
Set `base_branch` to that branch and `issue_number` to the actual Issue number.

```bash
set -e
git fetch origin "$base_branch"
base=$(git rev-parse FETCH_HEAD)
branch="research/coordinator-issue-$issue_number"
git worktree add -b "$branch" "../coordinator-issue-$issue_number" "$base"
cd "../coordinator-issue-$issue_number"
scratch=$(mktemp -d)
cli=market-history/research/development_coordinator/coordinator.py
gh issue view "$issue_number" --json url,state,title,body > "$scratch/issue.json"
issue_url=$(python -c 'import json,sys; print(json.load(sys.stdin)["url"])' < "$scratch/issue.json")
python "$cli" packet "$scratch/issue.json" "$branch" "$base" > "$scratch/task.md"
git push -u origin "$branch"
```

Inspect the task packet before sending it. The coordinator treats the Issue
as text and accepts the test command only from the operator's local command line.
Use a Cloud environment without production secrets or access to private
checkpoints. Start the task only after confirming the connection and usage path.

```bash
codex cloud exec --env "$cloud_env" --branch "$branch" "$(cat "$scratch/task.md")"
codex cloud status "$task_id"
codex cloud diff "$task_id"
```

Set `task_id` from the dispatch response. Keep the ID, terminal status, and
reviewed diff as dispatch evidence. Confirm the task worked from the pinned
base before applying it. From the pilot worktree, run
`codex cloud apply "$task_id"` after inspecting the diff, then stage only the
reviewed paths and commit them. Review any candidate test code before running it.

```bash
python "$cli" test "$branch" "$scratch/attempt1.json" -- \
  python -m unittest discover -s market-history/research/development_coordinator -v
```

Select the acceptance command that covers the Issue. The example runs the
coordinator's own test suite. If a test fails, its exit status is nonzero
and the evidence file retains the candidate SHA and test exit code.
Run the review separately so a failed test does not skip the revision request.

```bash
python "$cli" review "$issue_url" "$branch" "$base" "$scratch/attempt1.json" \
  revise "$review_findings" > "$scratch/revision.md"
gh issue comment "$issue_number" --body-file "$scratch/revision.md"
```

Hand the Issue comment to the same Codex task if follow-up is available.
If you start a new task, push the reviewed candidate first and record the new
task ID. Commit the fix, then repeat the test using a fresh evidence filename
such as `attempt2.json`. After reviewing the exact final diff, publish a draft PR.

```bash
python "$cli" review "$issue_url" "$branch" "$base" "$scratch/attempt2.json" \
  accept "$review_summary" > "$scratch/pr.md"
git push origin "$branch"
gh pr create --draft --base "$base_branch" --head "$branch" \
  --title "Research development pilot for #$issue_number" --body-file "$scratch/pr.md"
```

The coordinator's evidence assumes a trusted local operator and Python
invocation. It records the test command and exit status. Preserve test stdout
separately if the Issue requires output-level evidence. Keep candidate tests
and generated patches under review before use. GitHub permissions determine who
can publish a branch, comment, or open a draft PR.

## Pilot status on 2026-11-24

- Baseline `f9729d698cf9448c99aad1ef056abf0b6057e378` from
  `research/universal-agent-session-c-intelligence-e2e-20261123`.
- Local fixture flow verified with real Git commits and subprocess tests.
- GitHub allowed reading the repository. The integration returned 403
  `Resource not accessible by integration` on Issue creation and branch
  creation. CLI push authentication was also unavailable.
- Codex CLI exposed Cloud dispatch, but the read-only task list returned
  HTTP 401 when invoked with API-key variables removed. No Cloud task ID
  was issued and no remote candidate, revision, or draft PR was published.
