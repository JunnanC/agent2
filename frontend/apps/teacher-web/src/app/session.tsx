import { useQuery, useQueryClient } from "@tanstack/react-query";
import { authFlow, ApiError } from "@edu/auth-client";
import { meApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";

export interface SessionState {
  me?: Awaited<ReturnType<typeof meApi.retrieve>>;
  loading: boolean;
  error: ApiError | null;
  reload: () => void;
  logout: () => Promise<void>;
}

function isTransient(error: unknown): error is ApiError {
  return error instanceof ApiError &&
    (error.kind === "rate-limited" || error.kind === "network" || error.kind === "unavailable");
}

export function useSession(): SessionState {
  const queryClient = useQueryClient();
  const query = useQuery({
    queryKey: keys.me(),
    queryFn: () => meApi.retrieve(),
    retry: (failureCount, error) => failureCount < 2 && isTransient(error),
    retryDelay: (attempt, error) => Math.max(
      1000 * 2 ** attempt, error instanceof ApiError ? error.retryAfterMs ?? 0 : 0,
    ),
  });

  const error = query.error instanceof ApiError ? query.error : null;

  return {
    me: query.data,
    loading: query.isPending,
    error: query.data && isTransient(error) ? null : error,
    reload: () => { void query.refetch({ cancelRefetch: false }); },
    logout: async () => {
      try {
        await authFlow.logout();
      } finally {
        queryClient.clear();
      }
    },
  };
}
