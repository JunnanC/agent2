# Acceptance results

- [x] Preserve 4ada66c and isolate all new code on the codex/ repair branch.
- [x] Omitted recipients publish ALL_ACTIVE; explicit [] returns 400 without
  publication/task/audience side effects, including create-and-publish.
- [x] Selected recipients, invalid/duplicate/cross-course IDs and authorization
  boundaries covered by isolated API tests.
- [x] Double clicks share an in-flight publication; a lost response retries with
  the original key and canonical body. A new draft uses an independent key.
- [x] Retired parts/retakes writes reject before old successful-key replay;
  business state and old idempotency records are unchanged. Legal GET survives.
- [x] Nullable assistant profiles/responses, profile and session errors, and
  course switches stay inside the assistant panel. Late responses are ignored.
- [x] Real browser: current built full student app handles eight controlled
  scenarios; course management and the task list still operate.
- [x] Real browser: current local frontend plus real read-only deployed API for
  the dedicated regression student/course handles its missing assistant and
  still opens courses/tasks. This is not evidence of deploying the local fix.
- [x] Extension idempotency, changed key/reason, rejection, approval, repeat
  decision, history and both lists covered. Existing conflict code preserved.
- [x] Controlled SQLite: two parallel inserts using the actual generated-column
  table definition yield one insert and one unique-slot conflict.
- [x] Migration 0017 rejects legacy duplicate PENDING rows without rewriting them.
- [ ] Real isolated MySQL generated-column/index and lock/concurrency execution:
  blocked; no authorized isolated connection supplied, local driver build needs
  native build tools. The MySQL tests remain explicit skips.
- [x] Full backend/frontend, builds, typecheck, e2e types, ESLint, ruff, Django
  check and migration drift run with command/environment/exit-code/log records.
- [x] Existing mypy debt compared against clean 4ada66c: 458 errors, added 0,
  removed 0. No checks disabled and no ignores added.
- [x] 497 old evidence files, five triage evidence hashes and 1040 shared files
  match supplied manifests. Seal new evidence separately.
