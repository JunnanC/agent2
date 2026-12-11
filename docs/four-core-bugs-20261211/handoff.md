# Four core bug repair handoff

Base: 4ada66cb9d80c1feb3a9d46bfa0fdf9a090796c6. Branch:
codex/fix-four-core-bugs-20261211. Worktree:
C:/Users/GAN45/.codex/worktrees/fix-four-core-bugs-20261211/agent2.

Evidence: C:/Users/GAN45/agent2/outputs/fix-four-core-bugs-20261211-221500.
The authoritative final report is that directory's handoff.md and final-result.json;
the early verification-summary.json is a preliminary snapshot, not final acceptance.

| Issue | Status and change |
| --- | --- |
| Empty publication audience | Existing publish-route guard verified; this change also protects create-and-publish and gives both teacher publication flows stable retry keys and shared in-flight calls. Omitted API-client recipients now remain omitted. |
| Retired redo | Existing guards verified unchanged. New tests seed genuine successful idempotency records only in the isolated DB and verify the guard wins, permissions survive and business/history state remains identical. |
| Assistant white screen | Fixed nullable profile/response handling, session response validation, friendly unavailable states and unmounted mutation protection. Verified in real Chromium against controlled responses and the real dedicated course's read-only API. |
| Duplicate extensions | Reuse 0017 unchanged. Explicit course -> task -> pending-request locking matches approval; handle a competing pending insert through a savepoint and business conflict. SQLite controlled parallel unique-slot verification passes; real MySQL remains blocked. |

Full backend: 976 passed, six skips (five MySQL requirements and one optional
local workbook). Frontend: 388 tests across 72 files. Full builds/typecheck,
e2e types, ESLint, ruff, Django check and migration drift pass. Mypy still fails
with 458 existing diagnostics in 57 files; normalized baseline comparison adds
and removes zero diagnostics.

Migration 0017 must be included when deploying this branch's ancestor repairs.
Its persisted generated nullable task key has a unique index (not a SQLite-only
partial index). Any task with multiple historical PENDING rows causes the
preflight to stop with task identifiers. Do not delete/update historical requests
to force it through; obtain an authorized history-preserving resolution first.
MySQL DDL is not transactionally rolled back like the test SQLite migration.
The deployer must inspect actual migration/index state and run the real MySQL
tests on an isolated database before claiming database concurrency acceptance.

No deployment, PR, push, merge, shared database/Docker operation, assistant/KB
configuration change or shared history cleanup was performed. Prior regression
observed deployed baseline 42f07c5c; it did not prove 4ada66c was deployed. The
current local frontend/real API browser result does not close that deployment gap.
