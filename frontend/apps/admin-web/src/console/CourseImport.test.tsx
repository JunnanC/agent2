import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { request } from "@edu/auth-client";
import { CourseImport } from "./CourseImport";

vi.mock("@edu/auth-client", async (original) => {
  const actual = await original<typeof import("@edu/auth-client")>();
  return { ...actual, request: vi.fn() };
});
afterEach(cleanup);

it("prechecks a course file before confirming import and refreshes the roster on completion", async () => {
  const onComplete = vi.fn();
  let executed = false;
  vi.mocked(request).mockImplementation(async (path, options) => {
    if (path.endsWith("/precheck")) return { data: { public_id: "job-1", status: "PRECHECKING" }, meta: {} } as never;
    if (path.endsWith("/job-1")) {
      if (options?.method === "POST") executed = true;
      return { data: { public_id: "job-1", status: executed ? "COMPLETED" : "READY", summary: { total: 1, valid: 1, errors: 0, succeeded: 1, created: 0, failed: 0 }, items: [] }, meta: {} } as never;
    }
    return { data: [], meta: {} } as never;
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/teachers?teacher=t&course=c"]}>
    <CourseImport courseId="c" onComplete={onComplete} />
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(screen.getByText("批量导入课程学生"));
  fireEvent.change(screen.getByLabelText("课程学生名单文件"), { target: { files: [new File(["student_number,display_name\n20260001,学生甲"], "roster.csv")] } });
  fireEvent.click(screen.getByRole("button", { name: "预检名单" }));
  expect(await screen.findByRole("button", { name: "确认导入课程" })).toBeEnabled();
  expect(executed).toBe(false);
  fireEvent.click(screen.getByRole("button", { name: "确认导入课程" }));
  await waitFor(() => expect(onComplete).toHaveBeenCalledTimes(1));
  expect(screen.getByText(/已入班 1 人/)).toBeInTheDocument();
  expect(vi.mocked(request)).toHaveBeenCalledWith("/platform/courses/c/enrollment-imports/precheck", expect.objectContaining({ method: "POST", body: expect.any(FormData) }));
  client.clear();
});
