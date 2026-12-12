# Four core bug repair contract

The user's explicit repair request is the approved scope. Preserve the 4ada66c
fixes and all changes in the shared checkout. Work only on an isolated codex/
branch. Do not deploy, push, open a PR, merge, alter shared data/configuration,
or expand the work to timestamp precision, generation semantics or type debt.

1. Omitted recipients retain ALL_ACTIVE. Explicit empty recipients fail before
   publication, audience or task writes. Nonempty recipients select only valid
   active students. Retry the same logical publication with the same key.
2. Authorized retired redo writes return 409 with redo_retired/new_publication,
   before any historical idempotency replay. Preserve submissions and history.
3. Missing/null assistants and failed session creation stay inside the assistant
   panel. Keep course/task functions available and ignore late course responses.
4. One task has at most one PENDING extension. Same-key retries replay and
   mismatched requests keep the existing conflict contract. Preserve historical
   decisions; stop the migration when legacy duplicates exist.

Acceptance includes database state comparisons, full repository checks, actual
browser operation of the current built frontend, and separately reported real
MySQL verification. Missing isolated MySQL cannot be reported as passed.
