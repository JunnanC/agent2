import { useQuery, useQueryClient } from "@tanstack/react-query";
import { assessmentApi } from "@edu/api-client";

export function useStudentWorkspace(taskId: string, enabled: boolean) {
  const client = useQueryClient();
  const entry = useQuery({
    queryKey: ["student-workspace-entry", taskId],
    queryFn: async () => {
      const result = await assessmentApi.enterWorkspace(taskId);
      client.setQueryData(["student-workspace-state", taskId], result);
      return result;
    },
    enabled,
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 3000,
  });
  const state = useQuery({
    queryKey: ["student-workspace-state", taskId],
    queryFn: () => assessmentApi.workspace(taskId),
    enabled: enabled && entry.isSuccess && entry.data?.status !== "NOT_REQUIRED",
    refetchInterval: (query) => query.state.data?.status === "EXPIRED" ? false : 2000,
  });
  return { entry, status: state.data?.status ?? entry.data?.status,
    errorCode: state.data?.error_code, traceId: state.data?.preparation_trace_id };
}
