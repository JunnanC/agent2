import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { assessmentApi, taskApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { TaskDetail } from "./task-detail";

vi.mock("@edu/api-client", () => ({
  taskApi: { detail: vi.fn(), extensions: vi.fn(), requestExtension: vi.fn() },
  assessmentApi: { get: vi.fn(), history: vi.fn(), explainAnswer: vi.fn(), enterWorkspace: vi.fn() },
}));
vi.mock("@/components/course-agent", () => ({ CourseAgent: () => null }));
const fixture = {
  public_id: "task-1", title: "算法实验", course_id: "course-1", status: "ASSIGNED",
  assessment_available: true, window_start: "2026-01-01T00:00:00Z", allowed_actions: ["request_extension"], blockers: [], row_version: "2",
};
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(taskApi.detail).mockResolvedValue(fixture as never);
  vi.mocked(taskApi.extensions).mockResolvedValue([] as never);
  vi.mocked(assessmentApi.get).mockResolvedValue({ questions: [] } as never);
  vi.mocked(assessmentApi.history).mockResolvedValue([]);
});
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/experiments/task-1"]}>
    <Routes><Route path="/experiments/:taskId" element={<TaskDetail />} /><Route path="/experiments" element={<h1>我的实验</h1>} /></Routes>
  </MemoryRouter></ToastProvider></QueryClientProvider>);
}
it("提供轻量答题入口", async () => {
  show();
  expect(await screen.findByRole("link", { name: "进入实验答题" })).toHaveAttribute("href", "/experiments/task-1/assessment");
  expect(screen.queryByRole("button", { name: /启动|进入实验工作台|查看 AI 解析/ })).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: fixture.title, level: 1 })).toBeVisible();
  expect(screen.queryByText("学生门户")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: "返回教学班" })).toHaveAttribute("href", "/courses/course-1");
  fireEvent.click(screen.getByRole("link", { name: "返回实验列表" }));
  expect(await screen.findByRole("heading", { name: "我的实验" })).toBeVisible();
});
it("截止后在实验详情显示只读题目，并在对应题目生成解析", async () => {
  vi.mocked(taskApi.detail).mockResolvedValue({ ...fixture, status: "COMPLETED",
    effective_deadline: "2026-01-02T00:00:00Z", workspace_available: true } as never);
  vi.mocked(assessmentApi.get).mockResolvedValue({ review_only: true, sections: [], questions: [
    { id: "graded", title: "栈", task_type: "SINGLE_CHOICE", options: [], ai_explanation_available: true },
    { id: "ungraded", title: "队列", task_type: "SINGLE_CHOICE", options: [], explanation: "教师预设题解" },
  ] } as never);
  vi.mocked(assessmentApi.explainAnswer).mockResolvedValue({ reason: "后进先出。", next_step: "画出栈顶。",
    solution_language: "", solution_verified: false, solution_files: [] });
  show();
  const question = (await screen.findByRole("heading", { name: "1. 栈" })).closest("article")!;
  const ungraded = screen.getByRole("heading", { name: "2. 队列" }).closest("article")!;
  expect(within(ungraded).getByRole("button", { name: "AI 解析" })).toBeEnabled();
  expect(screen.queryByText("教师预设题解")).not.toBeInTheDocument();
  expect(screen.queryByText("教师题解")).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "查看答卷" })).not.toBeInTheDocument();
  expect(assessmentApi.enterWorkspace).not.toHaveBeenCalled();
  fireEvent.click(within(question).getByRole("button", { name: "AI 解析" }));
  expect(await within(question).findByText("后进先出。")).toBeInTheDocument();
  expect(assessmentApi.explainAnswer).toHaveBeenCalledWith("task-1", "graded");
  fireEvent.click(within(ungraded).getByRole("button", { name: "AI 解析" }));
  expect(await within(ungraded).findByText("后进先出。")).toBeInTheDocument();
  expect(assessmentApi.explainAnswer).toHaveBeenCalledWith("task-1", "ungraded");
});
it("旧格式任务提示重新发布", async () => {
  vi.mocked(taskApi.detail).mockResolvedValue({ ...fixture, assessment_available: false } as never);
  show();
  expect(await screen.findByText(/此任务使用已停用的工作区格式/)).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "进入实验答题" })).not.toBeInTheDocument();
});
it("保留版本检查的延期申请", async () => {
  vi.mocked(taskApi.requestExtension).mockResolvedValue({});
  show();
  fireEvent.click(await screen.findByRole("button", { name: "申请延期" }));
  fireEvent.change(screen.getByLabelText("申请原因"), { target: { value: "需要更多时间" } });
  expect(screen.getByRole("button", { name: "提交延期申请" })).toBeDisabled();
  fireEvent.change(screen.getByLabelText("申请延期至"), { target: { value: "2099-01-02T12:00" } });
  fireEvent.click(screen.getByRole("button", { name: "提交延期申请" }));
  await waitFor(() => expect(taskApi.requestExtension).toHaveBeenCalledWith("task-1", {
    reason: "需要更多时间", requested_deadline: new Date("2099-01-02T12:00").toISOString(),
  }, "2"));
});

it("显示已有待审核延期并阻止重复申请", async () => {
  vi.mocked(taskApi.extensions).mockResolvedValue([{
    public_id: "extension-1", task_id: "task-1", student_name: "学生", student_number: "",
    publication_title: "算法实验", created_at: "2026-01-01T00:00:00Z", requested_by: "student",
    original_deadline: "2026-01-02T00:00:00Z", requested_deadline: "2099-01-02T12:00:00Z",
    reason: "需要更多时间", status: "PENDING", effective_deadline: null, row_version: 1, decisions: [],
  }] as never);
  show();
  expect(await screen.findByText(/延期申请待审核/)).toBeVisible();
  expect(screen.getByText(/申请至/)).toHaveTextContent("1 月 2 日");
  expect(screen.getByText(/原因：需要更多时间/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "申请延期" })).not.toBeInTheDocument();
});

it("保留批准和拒绝历史、申请原因及教师备注", async () => {
  const record = {
    public_id: "approved", status: "APPROVED", requested_deadline: "2099-01-10T12:00:00Z",
    effective_deadline: "2099-01-08T12:00:00Z", original_deadline: "2099-01-02T12:00:00Z",
    created_at: "2026-12-07T10:00:00Z", reason: "补充实验结果",
    decisions: [{ public_id: "approval", decision: "APPROVE", reason: "同意延长至周五", created_at: "2026-12-07T11:00:00Z" }],
  };
  vi.mocked(taskApi.extensions).mockResolvedValue([
    record,
    { ...record, public_id: "rejected", status: "REJECTED", reason: "再次申请", effective_deadline: null,
      decisions: [{ public_id: "rejection", decision: "REJECT", reason: "请按已延长期限完成", created_at: "2026-12-07T12:00:00Z" }] },
    { ...record, public_id: "cancelled", status: "CANCELLED", decisions: [] },
  ] as never);
  vi.mocked(taskApi.detail).mockResolvedValue({ ...fixture, effective_deadline: "2099-01-08T12:00:00Z" } as never);
  show();
  const history = within(await screen.findByRole("region", { name: "延期申请记录" }));
  expect(history.getByText("延期申请已批准")).toBeVisible();
  expect(history.getByText("延期申请已拒绝")).toBeVisible();
  expect(history.getByText("延期申请已取消")).toBeVisible();
  expect(history.getAllByRole("listitem")).toHaveLength(3);
  expect(within(history.getAllByRole("listitem")[0]!).getByText(/申请原因：补充实验结果/)).toBeVisible();
  expect(history.getByText(/教师备注：同意延长至周五/)).toBeVisible();
  expect(history.getByText(/教师备注：请按已延长期限完成/)).toBeVisible();
  expect(history.getByText(/本次批准至/)).toHaveTextContent("1 月 8 日");
  expect(screen.getByText(/^开放/)).toHaveTextContent("截止 1 月 8 日");
  expect(screen.getByRole("button", { name: "申请延期" })).toBeEnabled();
});

it("延期记录加载失败时可重试，加载成功前不能重复申请", async () => {
  vi.mocked(taskApi.extensions).mockRejectedValueOnce(new Error("记录读取失败"));
  show();
  expect(await screen.findByText("无法读取延期申请")).toBeVisible();
  expect(screen.getByRole("button", { name: "申请延期" })).toBeDisabled();
  vi.mocked(taskApi.extensions).mockResolvedValue([]);
  fireEvent.click(screen.getByRole("button", { name: "重试" }));
  await waitFor(() => expect(screen.getByRole("button", { name: "申请延期" })).toBeEnabled());
});
