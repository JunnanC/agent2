import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { request } from "@edu/auth-client";
import { copyText } from "@edu/ui";
import { CourseImport } from "./CourseImport";

vi.mock("@edu/auth-client", async (original) => {
  const actual = await original<typeof import("@edu/auth-client")>();
  return { ...actual, request: vi.fn() };
});
vi.mock("@edu/ui", async (original) => ({ ...await original<typeof import("@edu/ui")>(), copyText: vi.fn() }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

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

it.each([true, false])("copies the entire activation code and reports success=%s", async (copied) => {
  const code = "0123456789abcdef:完整激活码_ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  vi.mocked(copyText).mockResolvedValue(copied);
  vi.mocked(request).mockImplementation(async (path) => ({ data: path.endsWith("/job-1") ? {
    job_id: "job-1", public_id: "job-1", status: "COMPLETED", summary: { succeeded: 1, created: 1, failed: 0 },
    items: [{ row_no: 2, student_name: "学生甲", student_number: "20260001", status: "SUCCEEDED", activation_code: code }],
  } : [], meta: {} }) as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={["/teachers?job=job-1"]}>
    <CourseImport courseId="c" onComplete={vi.fn()} />
  </MemoryRouter></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "复制 学生甲 的激活码" }));
  await waitFor(() => expect(copyText).toHaveBeenCalledExactlyOnceWith(code));
  if (copied) expect(await screen.findByText("第 2 行激活码已复制")).toBeVisible();
  else expect(await screen.findByRole("alert")).toHaveTextContent("浏览器未允许复制，请选中激活码手动复制");
  client.clear();
});
