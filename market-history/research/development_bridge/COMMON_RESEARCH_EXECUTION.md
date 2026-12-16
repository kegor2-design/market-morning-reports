# Common research execution — incremental activation contract

## Current evidence

First host inventory and database catalog succeeded and were read back from the private evidence branch. Detailed inventory lives in the private Bridge repository, not this public research repository. Inventory is still partial; actual date range and PIT data integrity remain unknown. The current worker is alive but its two handlers cannot execute arbitrary new research code. Its Development Coordinator reports BLOCKED_MISSING_EXACT_APPROVAL_SCOPE. Never weaken that check, and do not put tokens or credentials in requests.

## Architecture

- Trusted host controller: fixed typed requests, authenticated actor, immutable source commit, exact owner scope, per-job lease and unique ID; verifies immutable approved code and data snapshots, no GitHub-supplied shell argv.
- Trusted data exporter: separately reviewed, bounded read-only catalog/query templates using backtest_ro only. Creates private approved datasets with source hashes, event/publication/receipt times, coverage, rights and leakage flags. Does not pass DB or GitHub credentials to the research sandbox. Exporter not yet implemented for the new path.
- Candidate isolated worker: research_sandbox.py executes only a fixed Python entry point and one approved CSV, never a shell or host path from the request. Caller must verify host isolation first; no network, operating DB credentials, home tree or trade interfaces are intended to be exposed. Per-process resource bounds and output digest are provided; aggregate cgroup, tmpfs and process limits are still required. No automatic publication of stdout.
- Trusted result publisher: schema-specific sanitized metrics, immutable job receipt, code/data hash, costs and evaluation criteria, independent signature and replay checking. Not yet connected. Separate inventory evidence branch remains non-executable.
- Existing Supervisor/Coordinator: preserve checkpoints, classify blocked data versus environment failures, continue independent permitted tasks. Never elevate privilege, widen approval or turn an unverified result into a strategy performance claim.

## Gate before initial host activation

1. Reuse pinned inventory cycle and verify recurrence with archive identity checks, approved local read-only DB connection and isolated tagged schedule. Do not alter other cron entries. No recurrence has been installed.
2. Obtain non-secret live worker source and exact deployment approval binding. Choose dedicated unprivileged execution account, private controller-owned job/approval directories and no production filesystem exposure. Validate Ubuntu Python 3.12 / Bubblewrap availability and actual library mount paths; no fallback to unsandboxed execution.
3. Independently test real host isolation using synthetic fixtures: host file read denied, DB/GitHub credentials absent, network/socket access denied, read-only inputs, write confinement, output cap, total process/memory/disk/time limits and reliable process-tree cleanup. Existing per-process limits alone are insufficient. Test permission failures and interrupted runs. The boolean host_isolation_verified parameter is not itself evidence.
4. Integrate only after explicit scope and security verification. First research job: small bounded sample of historical execution/accounting data, metadata/provenance before any real backtest. Confirm signed receipt and reproduce result with same input/code hash. Do not publish raw data or stdout. No arbitrary auto-update or unreviewed remote command support.
5. For new deterministic recipe parameters within the preapproved capability, dispatch without recurring owner input; any newly privileged operation or arbitrary new executable remains outside that approval. This is the boundary that must be implemented and validated; current candidate alone cannot provide unattended execution.

## Current verification

Local 9 unit tests passed for input hashes, approval, duplicate fields, symlink refusal, unavailable host gate and constructed sandbox arguments. Actual Linux sandbox runtime not tested because bwrap is absent in the local environment and local user is root. No live deployment or new server research result. Do not use the candidate in production. All PIT gates and zero additional paid API policy remain. Validated strategies this step: 0.
