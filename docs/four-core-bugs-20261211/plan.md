# Implementation and verification plan

Use 4ada66c as the base; it descends from shared HEAD and includes the earlier
repairs. Reuse its publish serializer, retired write guards, generated unique
slot and migration 0017 rather than replacing them with the deployed old code.

Extend the create-and-publish serializer to reject an explicit empty audience.
Keep publication attempt keys and in-flight promises in the teacher caller so a
lost response and repeated click do not become a new publication request.

Model nullable assistant responses in the API client. Gate all dependent reads
on an actual profile, validate session creation before reading its ID, display
plain unavailable states, and discard mutation results after the course panel
unmounts. Existing course-scoped query keys and keyed mounts isolate queries.

Make extension locking explicitly course -> task -> pending request, matching
the approval path. Retain the generated unique column, and translate a competing
pending insert into the existing extension conflict after a savepoint rollback.

Use only rollback test databases, local temporary SQLite files and a local
browser fixture server for destructive/legacy tests. A second local frontend
server forwards GET/HEAD only to the real API using the dedicated regression
student's existing session; no shared cookie/cache/configuration is changed.
