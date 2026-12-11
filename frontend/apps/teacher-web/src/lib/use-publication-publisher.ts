import { useCallback, useRef } from "react";
import { teachingApi, type Publication } from "@edu/api-client";
import { newIdempotencyKey } from "@edu/auth-client";

/** Keep a lost-response retry on the same request; each new draft has its own key. */
export function usePublicationPublisher(courseId: string) {
  const attempts = useRef(new Map<string, { key: string; pending?: Promise<Publication> }>());
  return useCallback((publication: Publication, enrollmentIds: string[]) => {
    if (!enrollmentIds.length) return Promise.reject(new Error("至少选择一名学生"));
    const recipients = [...enrollmentIds].sort();
    const signature = JSON.stringify([courseId, publication.public_id, publication.row_version, recipients]);
    let attempt = attempts.current.get(signature);
    if (attempt?.pending) return attempt.pending;
    attempt ??= { key: newIdempotencyKey() };
    attempts.current.set(signature, attempt);
    const current = attempt;
    current.pending = teachingApi.publishPublication(courseId, publication.public_id, publication.row_version, recipients, current.key)
      .catch((error: unknown) => { current.pending = undefined; throw error; });
    return current.pending;
  }, [courseId]);
}
