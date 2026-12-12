import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@edu/ui";
import { teachingApi } from "@edu/api-client";
import { Publishing } from "./publishing";

vi.mock("@edu/api-client", () => ({ teachingApi: {
  courseResource: vi.fn(async () => ({ rows: [{ public_id: "chapter-1", title: "第一章" }], total: 1 })),
  templates: vi.fn(async () => ({ rows: [] })),
  rubrics: vi.fn(async () => ({ rows: [] })),
  publications: vi.fn(async () => ({ rows: [{ public_id: "p1", status: "DRAFT", title: "实验", template_version_id: "v1" }] })),
  templateVersion: vi.fn(async () => ({ public_id: "v1", status: "PUBLISHED", row_version: "9" })),
  createPublication: vi.fn(),
  precheckRuns: vi.fn(async () => ({ rows: [{ status: "PASSED", stage_results: [] }] })),
  precheck: vi.fn(),
  enrollments: vi.fn(), publishPublication: vi.fn(),
} }));
afterEach(cleanup);
it("opens student search before publishing and sends only the selected enrollment", async () => {
  vi.mocked(teachingApi.publications).mockResolvedValueOnce({ rows: [{ public_id: "p1", status: "DRAFT", title: "部分学生实验", row_version: "3", allowed_actions: ["publish"] }] } as never);
  vi.mocked(teachingApi.enrollments).mockResolvedValue({ rows: [
    { public_id: "en-1", student_name: "张三", student_number: "001201", status: "ACTIVE" },
    { public_id: "en-2", student_name: "李四", student_number: "001202", status: "ACTIVE" },
  ], total: 2 } as never);
  vi.mocked(teachingApi.publishPublication).mockResolvedValue({ status: "PUBLISHED" } as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/c1/publishing"]}><Routes>
    <Route path="/courses/:courseId/publishing" element={<Publishing />} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "发布" }));
  await screen.findByRole("checkbox", { name: "选择张三" });
  expect(teachingApi.publishPublication).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: "搜索学生" }), { target: { value: "001202" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "选择李四" }));
  fireEvent.click(screen.getByRole("button", { name: "发布给 1 名学生" }));
  await waitFor(() => expect(teachingApi.publishPublication).toHaveBeenCalledWith("c1", "p1", "3", ["en-2"], expect.any(String)));
  client.clear();
});
it("预检没有阶段记录时仍显示失败状态和原因", async () => {
  vi.mocked(teachingApi.precheckRuns).mockResolvedValueOnce({ rows: [{
    public_id: "failed-run", template_version_id: "v1",
    status: "FAILED", stage_results: [], error_code: "PRECHECK_WORKER_FAILED", error_detail: {},
  }], total: 1, page: 1, pageSize: 1 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/c1/publishing"]}><Routes>
    <Route path="/courses/:courseId/publishing" element={<Publishing />} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);

  expect(await screen.findByText("预检服务执行失败，请重新预检。")).toBeInTheDocument();
  expect(screen.getByText("未通过")).toBeInTheDocument();
  expect(screen.queryByText("预检进行中")).not.toBeInTheDocument();
  client.clear();
});

it("reuses an already published template's precheck without sending a conflicting command", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/c1/publishing"]}><Routes><Route path="/courses/:courseId/publishing" element={<Publishing />} /></Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "检查预检状态" }));
  await waitFor(() => expect(teachingApi.templateVersion).toHaveBeenCalledWith("c1", "v1"));
  expect(await screen.findByText("该模板版本已通过预检，可直接发布实验")).toBeInTheDocument();
  expect(teachingApi.precheck).not.toHaveBeenCalled();
  client.clear();
});

it("redirects legacy template publication links to the unified editor", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/c1/publishing?template=template-1"]}><Routes>
    <Route path="/courses/:courseId/publishing" element={<Publishing />} />
    <Route path="/courses/c1/templates/template-1/edit" element={<h1>模板配置</h1>} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
  expect(await screen.findByRole("heading", { name: "模板配置" })).toBeInTheDocument();
  expect(screen.queryByText("创建发布草稿")).not.toBeInTheDocument();
  client.clear();
});

it("counts expired, future, active and manually closed experiments separately", async () => {
  const now = Date.now();
  const timing = (start: number, end: number) => ({ window_start: new Date(now + start).toISOString(), window_end: new Date(now + end).toISOString() });
  vi.mocked(teachingApi.publications).mockResolvedValueOnce({ rows: [
    { public_id: "past", title: "过期实验", status: "PUBLISHED", ...timing(-60_000, -30_000) },
    { public_id: "future", title: "未来实验", status: "PUBLISHED", ...timing(60_000, 120_000) },
    { public_id: "active", title: "开放实验", status: "PUBLISHED", ...timing(-60_000, 120_000) },
    { public_id: "closed", title: "关闭实验", status: "CLOSED", ...timing(-60_000, -30_000) },
  ] } as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/c1/publishing"]}><Routes>
    <Route path="/courses/:courseId/publishing" element={<Publishing />} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
  expect(await screen.findByRole("status", { name: "实验状态统计" })).toHaveTextContent("待开放 1 · 进行中 1 · 已截止 1 · 已关闭 1");
  expect((await screen.findByText("过期实验")).closest("li")).toHaveTextContent("已截止");
  client.clear();
});
