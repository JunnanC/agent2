import type { ReactNode } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { meApi } from "@edu/api-client";
import { ApiError } from "@edu/auth-client";
import { keys } from "@edu/query-keys";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { useSession } from "./session";

vi.mock("@edu/api-client", () => ({ meApi: { retrieve: vi.fn() } }));

const me = { username: "teacher", portal: "TEACHING" } as Awaited<ReturnType<typeof meApi.retrieve>>;
const limited = new ApiError({
  method: "GET", url: "/api/v2/me", kind: "rate-limited", status: 429, retryAfterMs: 1500,
});
let client: QueryClient;

beforeEach(() => {
  client = new QueryClient();
  vi.mocked(meApi.retrieve).mockReset();
});
afterEach(() => client.clear());

function renderSession() {
  function Wrapper({ children }: { children: ReactNode }) {
    return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
  }
  return renderHook(useSession, { wrapper: Wrapper });
}

it("waits for the rate limit to reset before retrying initial session verification", async () => {
  vi.mocked(meApi.retrieve).mockRejectedValueOnce(limited).mockResolvedValueOnce(me);
  const started = Date.now();
  const { result } = renderSession();

  expect(result.current.loading).toBe(true);
  expect(result.current.error).toBeNull();
  await waitFor(() => expect(result.current.me).toEqual(me), { timeout: 3000 });
  expect(meApi.retrieve).toHaveBeenCalledTimes(2);
  expect(Date.now() - started).toBeGreaterThanOrEqual(1500);
});

it("keeps the confirmed session on a transient refresh failure and surfaces an authorization error", async () => {
  const unavailable = new ApiError({
    method: "GET", url: "/api/v2/me", kind: "unavailable", status: 503,
  });
  const denied = new ApiError({
    method: "GET", url: "/api/v2/me", kind: "forbidden", status: 403,
  });
  vi.mocked(meApi.retrieve).mockResolvedValueOnce(me).mockRejectedValue(unavailable);
  const { result } = renderSession();
  await waitFor(() => expect(result.current.me).toEqual(me));

  act(() => result.current.reload());
  await waitFor(() => expect(client.getQueryState(keys.me())?.status).toBe("error"), { timeout: 4500 });
  expect(result.current.me).toEqual(me);
  expect(result.current.error).toBeNull();

  vi.mocked(meApi.retrieve).mockRejectedValue(denied);
  act(() => result.current.reload());
  await waitFor(() => expect(result.current.error).toBe(denied));
  expect(meApi.retrieve).toHaveBeenCalledTimes(5);
});
