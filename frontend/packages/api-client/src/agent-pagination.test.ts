import { beforeEach, expect, it, vi } from "vitest";
import { request } from "@edu/auth-client";
import { agentApi } from "./index";

vi.mock("@edu/auth-client", () => ({ request: vi.fn(), newIdempotencyKey: vi.fn() }));
beforeEach(() => vi.resetAllMocks());

const page = (id: string, more: boolean, cursor: string | null, total = 2) => ({
  data: [{ public_id: id, body: "中文来源与诊断".repeat(1000), research_diagnostics: { steps: [{ status: "SUCCEEDED" }] } }],
  meta: { trace_id: "page-trace", pagination: { version: 1, has_more: more, next_cursor: cursor, snapshot_total: total } },
});

it("reads every page before exposing a complete long history", async () => {
  vi.mocked(request).mockResolvedValueOnce(page("first", true, "cursor-2"))
    .mockResolvedValueOnce(page("second", false, null));
  const result = await agentApi.messages("session-1");
  expect(result.rows.map(row => row.public_id)).toEqual(["first", "second"]);
  expect(result.total).toBe(2);
  expect(result.rows[1]?.body).toBe("中文来源与诊断".repeat(1000));
  expect(result.rows[1]?.research_diagnostics?.steps[0]?.status).toBe("SUCCEEDED");
  expect(request).toHaveBeenLastCalledWith("/agent-sessions/session-1/messages", { query: { cursor: "cursor-2" } });
});

it("propagates a truncated JSON/read failure instead of returning a partial history", async () => {
  vi.mocked(request).mockResolvedValueOnce(page("first", true, "cursor-2"))
    .mockRejectedValueOnce(new SyntaxError("Unterminated string"));
  await expect(agentApi.messages("session-1")).rejects.toThrow("Unterminated string");
});

it.each(["duplicate", "missing-contract", "wrong-count", "repeating-cursor"])("rejects %s without silently dropping rows", async (failure) => {
  vi.mocked(request).mockResolvedValueOnce(page("first", true, "cursor-2"));
  vi.mocked(request).mockResolvedValueOnce(failure === "duplicate" ? page("first", false, null)
    : failure === "missing-contract" ? { data: [], meta: {} }
      : failure === "wrong-count" ? page("second", false, null, 3)
        : page("second", true, "cursor-2"));
  await expect(agentApi.messages("session-1")).rejects.toThrow(/分页|历史/);
});
