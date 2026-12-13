import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, expect, it, vi } from "vitest";
import { taskApi } from "@edu/api-client";
import type { ExtensionRequest, Task } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { Experiments } from "./experiments";

vi.mock("@edu/api-client", () => ({
  taskApi: { list: vi.fn(), extensions: vi.fn(), requestExtension: vi.fn() },
}));
const fixture: Task = {
  public_id: "task-1", title: "算法实验", course_id: "course-1", publication_id: "pub-1", status: "IN_PROGRESS",
  progress: 0, assessment_available: true, window_start: "2026-01-01T00:00:00Z",
  allowed_actions: ["request_extension"], blockers: [], row_version: "2",
};
const record: ExtensionRequest = {
  public_id: "extension-1", task_id: "task-1", student_name: "学生", student_number: "",
  publication_title: "算法实验", created_at: "2026-01-01T00:00:00Z", requested_by: "student",
  original_deadline: "2026-01-02T00:00:00Z", requested_deadline: "2099-01-02T12:00:00Z",
  reason: "需要更多时间", status: "PENDING", effective_deadline: null, row_version: 1, decisions: [],
};
function list(rows: Task[]) { return { rows, page: 1, pageSize: 100, total: rows.length }; }
beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(taskApi.list).mockResolvedValue(list([fixture]));
  vi.mocked(taskApi.extensions).mockResolvedValue([]);
  vi.mocked(taskApi.requestExtension).mockResolvedValue({});
});
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter><Experiments /></MemoryRouter></ToastProvider></QueryClientProvider>);
  return client;
}
async function open() {
  fireEvent.click(await screen.findByRole("button", { name: "申请延期" }));
  await waitFor(() => expect(taskApi.extensions).toHaveBeenCalledWith("task-1"));
  return within(screen.getByRole("dialog"));
}
it("未提交实验在截止前后均可从列表申请，已提交或已结束任务不显示申请入口", async () => {
  vi.mocked(taskApi.list).mockResolvedValue(list([
    { ...fixture, title: "进行中实验", effective_deadline: "2099-01-01T00:00:00Z" },
    { ...fixture, public_id: "closed", title: "已截止实验", effective_deadline: "2026-01-02T00:00:00Z" },
    { ...fixture, public_id: "submitted", title: "已交实验", submitted_at: "2026-01-01T00:00:00Z" },
    { ...fixture, public_id: "completed", title: "完成实验", status: "COMPLETED" },
    { ...fixture, public_id: "blocked", title: "不可申请实验", allowed_actions: [] },
  ]));
  show();
  await screen.findByRole("link", { name: "进行中实验" });
  for (const title of ["进行中实验", "已截止实验"]) {
    expect(within(screen.getByRole("link", { name: title }).closest("tr")!).getByRole("button", { name: "申请延期" })).toBeEnabled();
  }
  for (const title of ["已交实验", "完成实验", "不可申请实验"]) {
    expect(within(screen.getByRole("link", { name: title }).closest("tr")!).queryByRole("button", { name: "申请延期" })).not.toBeInTheDocument();
  }
  expect(taskApi.extensions).not.toHaveBeenCalled();
});
it("列表申请校验原因和延期时间，发送版本并刷新列表", async () => {
  const client = show();
  const dialog = await open();
  fireEvent.change(dialog.getByLabelText("申请原因"), { target: { value: " 需要更多时间 " } });
  expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeDisabled();
  fireEvent.change(dialog.getByLabelText("申请延期至"), { target: { value: "2020-01-02T12:00" } });
  expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeDisabled();
  fireEvent.change(dialog.getByLabelText("申请延期至"), { target: { value: "2099-01-02T12:00" } });
  await waitFor(() => expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeEnabled());
  vi.mocked(taskApi.extensions).mockResolvedValue([record]);
  fireEvent.click(dialog.getByRole("button", { name: "提交延期申请" }));
  await waitFor(() => expect(taskApi.requestExtension).toHaveBeenCalledWith("task-1", {
    reason: "需要更多时间", requested_deadline: new Date("2099-01-02T12:00").toISOString(),
  }, "2"));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  await waitFor(() => expect(taskApi.list).toHaveBeenCalledTimes(2));
  client.clear();
});
it("延期日期必须晚于实验当前截止时间", async () => {
  vi.mocked(taskApi.list).mockResolvedValue(list([{ ...fixture, effective_deadline: "2099-01-10T00:00:00Z" }]));
  show();
  const dialog = await open();
  fireEvent.change(dialog.getByLabelText("申请原因"), { target: { value: "补充结果" } });
  fireEvent.change(dialog.getByLabelText("申请延期至"), { target: { value: "2099-01-02T12:00" } });
  expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeDisabled();
});
it("列表弹窗显示待审核记录并阻止重复申请", async () => {
  vi.mocked(taskApi.extensions).mockResolvedValue([record]);
  show();
  const dialog = await open();
  expect(await dialog.findByText("延期申请待审核")).toBeVisible();
  expect(dialog.getByText(/原因：需要更多时间/)).toBeVisible();
  expect(dialog.queryByRole("button", { name: "提交延期申请" })).not.toBeInTheDocument();
  expect(dialog.queryByLabelText("申请原因")).not.toBeInTheDocument();
});
it("保留批准和拒绝历史、申请原因与教师备注", async () => {
  vi.mocked(taskApi.extensions).mockResolvedValue([
    { ...record, status: "APPROVED", effective_deadline: "2099-01-08T12:00:00Z",
      decisions: [{ public_id: "approval", decision: "APPROVE", reason: "同意延长至周五", created_at: record.created_at }] },
    { ...record, public_id: "rejected", status: "REJECTED",
      decisions: [{ public_id: "rejection", decision: "REJECT", reason: "请按已延长期限完成", created_at: record.created_at }] },
    { ...record, public_id: "cancelled", status: "CANCELLED" },
  ]);
  show();
  const dialog = await open();
  const history = within(await dialog.findByRole("region", { name: "延期申请记录" }));
  expect(history.getAllByRole("listitem")).toHaveLength(3);
  expect(history.getByText("延期申请已批准")).toBeVisible();
  expect(history.getByText("延期申请已拒绝")).toBeVisible();
  expect(history.getByText("延期申请已取消")).toBeVisible();
  expect(history.getByText(/教师备注：同意延长至周五/)).toBeVisible();
  expect(history.getByText(/教师备注：请按已延长期限完成/)).toBeVisible();
  expect(history.getByText(/本次批准至/)).toHaveTextContent("1 月 8 日");
});
it("记录加载失败时可重试，成功前不可提交", async () => {
  vi.mocked(taskApi.extensions).mockRejectedValueOnce(new Error("记录读取失败"));
  show();
  const dialog = await open();
  expect(await dialog.findByText("无法读取延期申请")).toBeVisible();
  fireEvent.change(dialog.getByLabelText("申请原因"), { target: { value: "需要更多时间" } });
  fireEvent.change(dialog.getByLabelText("申请延期至"), { target: { value: "2099-01-02T12:00" } });
  expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeDisabled();
  fireEvent.click(dialog.getByRole("button", { name: "重试" }));
  await waitFor(() => expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeEnabled());
});
it("提交失败保留表单，允许修正后重试", async () => {
  vi.mocked(taskApi.requestExtension).mockRejectedValueOnce(new Error("网络异常"));
  show();
  const dialog = await open();
  fireEvent.change(dialog.getByLabelText("申请原因"), { target: { value: "需要更多时间" } });
  fireEvent.change(dialog.getByLabelText("申请延期至"), { target: { value: "2099-01-02T12:00" } });
  await waitFor(() => expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeEnabled());
  fireEvent.click(dialog.getByRole("button", { name: "提交延期申请" }));
  expect(await screen.findByText("网络异常")).toBeVisible();
  expect(dialog.getByLabelText("申请原因")).toHaveValue("需要更多时间");
  await waitFor(() => expect(dialog.getByRole("button", { name: "提交延期申请" })).toBeEnabled());
  fireEvent.click(dialog.getByRole("button", { name: "提交延期申请" }));
  await waitFor(() => expect(taskApi.requestExtension).toHaveBeenCalledTimes(2));
});
