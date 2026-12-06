import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@edu/ui";
import { labAssessmentApi, teachingApi } from "@edu/api-client";
import { TemplateEditor } from "./template-editor";

vi.mock("@/components/assessment-questions", () => ({ AssessmentQuestions: () => <p>题目编辑</p> }));
vi.mock("@edu/api-client", () => ({ labAssessmentApi: { environments: vi.fn() }, teachingApi: {
  template: vi.fn(), templateVersions: vi.fn(), templateVersion: vi.fn(), precheckRuns: vi.fn(),
  precheck: vi.fn(), updateTemplateVersion: vi.fn(), createPublication: vi.fn(), rubrics: vi.fn(), enrollments: vi.fn(),
} }));
const version = { public_id: "v1", status: "DRAFT", row_version: "5", version_no: 1, chapters: [{ tasks: [{ task_type: "SINGLE_CHOICE" }] }] };
const clients: QueryClient[] = [];
afterEach(() => { cleanup(); clients.splice(0).forEach((client) => client.clear()); });
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(teachingApi.template).mockResolvedValue({ public_id: "template", name: "排序实验" } as never);
  vi.mocked(teachingApi.templateVersions).mockResolvedValue({ rows: [version], total: 1 } as never);
  vi.mocked(teachingApi.enrollments).mockResolvedValue({ rows: [
    { public_id: "enrollment-1", student_id: "student-1", student_name: "张三", student_number: "2026001", status: "ACTIVE" },
  ], total: 1, page: 1, pageSize: 100 } as never);
  vi.mocked(labAssessmentApi.environments).mockResolvedValue({ rows: [{ public_id: "env", display_name: "课程 Python" }] } as never);
});
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  clients.push(client);
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/course/templates/template/edit"]}><Routes>
    <Route path="/courses/:courseId/templates/:templateId/edit" element={<TemplateEditor />} />
    <Route path="/courses/:courseId/publishing" element={<h1>发布列表</h1>} />
  </Routes></MemoryRouter></ToastProvider></QueryClientProvider>);
}

it("选择课程环境后保存到当前模板版本", async () => {
  show();
  await screen.findByRole("option", { name: "课程 Python" });
  fireEvent.change(screen.getByLabelText("运行环境"), { target: { value: "env" } });
  await waitFor(() => expect(teachingApi.updateTemplateVersion).toHaveBeenCalledWith("course", "v1", { environment_id: "env" }, "5"));
});

it("在同一页完成预检并发布纯选择题实验", async () => {
  vi.mocked(teachingApi.templateVersion).mockResolvedValue({ ...version, status: "PRECHECK_PASSED", row_version: "7" } as never);
  vi.mocked(teachingApi.createPublication).mockResolvedValue({ status: "PUBLISHED" } as never);
  show();
  await screen.findByRole("heading", { name: "排序实验" });
  fireEvent.change(screen.getByLabelText("开放时间"), { target: { value: "2026-12-04T09:00" } });
  fireEvent.change(screen.getByLabelText("截止时间"), { target: { value: "2026-12-05T09:00" } });
  fireEvent.click(screen.getByRole("button", { name: "发布实验" }));
  await screen.findByRole("checkbox", { name: "选择张三" });
  fireEvent.click(await screen.findByRole("button", { name: "一键全选" }));
  fireEvent.click(screen.getByRole("button", { name: "发布给 1 名学生" }));
  expect(await screen.findByRole("heading", { name: "发布列表" }, { timeout: 4000 })).toBeInTheDocument();
  expect(teachingApi.precheck).toHaveBeenCalledWith("course", "v1", "5");
  expect(teachingApi.createPublication).toHaveBeenCalledWith("course", expect.objectContaining({
    publish_now: true, template_version_id: "v1", template_row_version: 7, report_required: false,
    audience_mode: "SELECTED", selected_enrollment_ids: ["enrollment-1"],
  }), expect.any(String));
});

it("预检失败时保留当前页并显示原因", async () => {
  vi.mocked(teachingApi.templateVersion).mockResolvedValue({ ...version, status: "PRECHECK_FAILED" } as never);
  vi.mocked(teachingApi.precheckRuns).mockResolvedValue({ rows: [{ status: "FAILED", error_code: "TEMPLATE_VALIDATION_ERROR",
    error_detail: { reference_solutions: "reference_does_not_pass_samples" } }] } as never);
  show();
  await screen.findByRole("heading", { name: "排序实验" });
  fireEvent.change(screen.getByLabelText("开放时间"), { target: { value: "2026-12-04T09:00" } });
  fireEvent.change(screen.getByLabelText("截止时间"), { target: { value: "2026-12-05T09:00" } });
  fireEvent.click(screen.getByRole("button", { name: "发布实验" }));
  await screen.findByRole("checkbox", { name: "选择张三" });
  fireEvent.click(await screen.findByRole("button", { name: "一键全选" }));
  fireEvent.click(screen.getByRole("button", { name: "发布给 1 名学生" }));
  expect(await screen.findByText(/参考解未通过公开示例/, {}, { timeout: 4000 })).toBeInTheDocument();
  expect(teachingApi.createPublication).not.toHaveBeenCalled();
});
