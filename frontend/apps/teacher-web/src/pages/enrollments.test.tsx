import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@edu/ui";
import { teachingApi, teachingAgentApi } from "@edu/api-client";
import type { Enrollment, ExtensionRequest, ImportJob, Invitation } from "@edu/api-client";
import { CourseLayout } from "@/app/course-layout";

const writeText = vi.fn(async () => {});
vi.mock("@edu/api-client", () => ({ teachingAgentApi: { profiles: vi.fn(async () => []), options: vi.fn(async () => ({ model_routes: [] })) }, teachingApi: {
  enrollments: vi.fn(async () => ({ rows: [], total: 0 })), course: vi.fn(async () => ({ title: "课程", summary: "课程详细说明", term_name: "Legacy Current Term", active_enrollment_count: 1 })),
  reviewEnrollment: vi.fn(), removeEnrollment: vi.fn(),
  extensionRequests: vi.fn(async () => ({ rows: [], total: 0 })), decideExtension: vi.fn(),
  publications: vi.fn(async () => ({ rows: [], total: 0 })),
  templates: vi.fn(async () => ({ rows: [], total: 0 })),
  courses: vi.fn(async () => ({ rows: [], total: 0 })),
  invitations: vi.fn(async () => ({ rows: [{ public_id: "old", code: "abc***", status: "ACTIVE" }] })),
  createInvitation: vi.fn(async () => ({ public_id: "new", code: "plain-code-123" })),
  imports: { list: vi.fn(async () => []), precheck: vi.fn(), get: vi.fn(), execute: vi.fn() },
} }));
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  vi.mocked(teachingApi.enrollments).mockResolvedValue({ rows: [], total: 0, page: 1, pageSize: 20 });
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); vi.clearAllMocks(); });

function CoursePage() {
  const { pathname } = useLocation();
  return <CourseLayout><p>实验列表</p><output aria-label="当前地址">{pathname}</output></CourseLayout>;
}

function renderEnrollments(path = "/courses/c") {
  vi.stubGlobal("navigator", { clipboard: { writeText } });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={[path]}>
    <Routes><Route path="/courses/:courseId/*" element={<CoursePage />} /></Routes>
  </MemoryRouter></ToastProvider></QueryClientProvider>);
  return client;
}

it("opens extension approval separately from enrollment approval", async () => {
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "延期申请" }));
  const dialog = within(screen.getByRole("dialog", { name: "延期申请" }));
  expect(await dialog.findByRole("heading", { name: "实验延期申请" })).toBeVisible();
  expect(dialog.getAllByRole("heading", { name: "实验延期申请" })).toHaveLength(1);
  expect(teachingApi.extensionRequests).toHaveBeenCalledWith("c", { status: "PENDING", page: 1 });
  expect(dialog.queryByText("批准入班")).not.toBeInTheDocument();
  client.clear();
});

it("also exposes extension review in teaching class management", async () => {
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "教学班管理" }));
  const tools = within(screen.getByRole("dialog", { name: "教学班管理" }));
  fireEvent.click(tools.getByRole("button", { name: /延期申请/ }));
  const review = within(screen.getByRole("dialog", { name: "延期申请" }));
  expect(await review.findByRole("heading", { name: "实验延期申请" })).toBeVisible();
  expect(review.getAllByRole("heading", { name: "实验延期申请" })).toHaveLength(1);
  expect(review.getByRole("button", { name: "返回教学班管理" })).toBeVisible();
  expect(teachingApi.extensionRequests).toHaveBeenCalledWith("c", { status: "PENDING", page: 1 });
  client.clear();
});

it.each(["direct", "management"])("renders a single extension review form from %s", async (entry) => {
  vi.mocked(teachingApi.extensionRequests).mockResolvedValueOnce({ rows: [{
    public_id: "request-1", task_id: "task", student_name: "回归学生", student_number: "2026001",
    publication_title: "排序实验", reason: "补充实验结果", status: "PENDING", row_version: 1,
    requested_deadline: "2099-01-02T12:00:00Z", original_deadline: "2099-01-01T12:00:00Z",
    effective_deadline: null, decisions: [], created_at: "2026-12-07T12:00:00Z", requested_by: "student",
  } satisfies ExtensionRequest], total: 1, page: 1, pageSize: 20 });
  const client = renderEnrollments();
  if (entry === "management") {
    fireEvent.click(await screen.findByRole("button", { name: "教学班管理" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /延期申请/ }));
  } else fireEvent.click(await screen.findByRole("button", { name: "延期申请" }));
  const dialog = within(screen.getByRole("dialog", { name: "延期申请" }));
  fireEvent.click(await dialog.findByRole("button", { name: "审核延期" }));
  expect(dialog.getAllByRole("heading", { name: "实验延期申请" })).toHaveLength(1);
  expect(dialog.getAllByRole("form", { name: "审核延期申请" })).toHaveLength(1);
  client.clear();
});

it("opens the course development assistant without leaving the experiment list", async () => {
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "开发助手" }));
  const dialog = within(screen.getByRole("dialog", { name: "开发助手" }));
  expect(await dialog.findByText("尚未开放")).toBeVisible();
  expect(teachingAgentApi.profiles).toHaveBeenCalledWith("c");
  expect(teachingAgentApi.options).toHaveBeenCalledWith("c");
  client.clear();
});

it("shows semester and counts as separate items without the course description", async () => {
  const client = renderEnrollments();
  expect(await screen.findByRole("heading", { name: "课程", level: 1 })).toBeVisible();
  const facts = within(await screen.findByRole("list", { name: "课程概况" }));
  await waitFor(() => expect(facts.getAllByRole("listitem").map((item) => item.textContent)).toEqual(["当前学期", "1 名学生", "0 个实验"]));
  expect(screen.queryByText("课程简介")).not.toBeInTheDocument();
  expect(screen.queryByText("课程详细说明")).not.toBeInTheDocument();
  client.clear();
});

it("removes templates and course management entries while keeping the experiment list", async () => {
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "教学班管理" }));
  expect(screen.queryByRole("button", { name: /实验模板/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /管理教学班/ })).not.toBeInTheDocument();
  const tools = screen.getByRole("dialog", { name: "教学班管理" });
  expect(within(tools).getByRole("button", { name: /实验发布/ })).toBeVisible();
  expect(screen.getByText("实验列表")).toBeInTheDocument();
  expect(screen.getByLabelText("当前地址")).toHaveTextContent(/^\/courses\/c$/);
  fireEvent.click(within(tools).getByRole("button", { name: "关闭" }));
  expect(screen.getByText("实验列表")).toBeVisible();
  expect(screen.getByLabelText("当前地址")).toHaveTextContent(/^\/courses\/c$/);
  client.clear();
});

it("old templates addresses show the experiment list without restoring the removed dialog", async () => {
  const client = renderEnrollments("/courses/c/templates");
  await screen.findByRole("heading", { name: "课程", level: 1 });
  expect(screen.getByText("实验列表")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("当前地址")).toHaveTextContent(/^\/courses\/c\/templates$/);
  client.clear();
});

it("opens invitation management and copies a new code when the old code is masked", async () => {
  const client = renderEnrollments();
  expect(screen.queryByRole("group", { name: "课程邀请码" })).not.toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "课程邀请码" }));
  const dialog = within(screen.getByRole("dialog", { name: "课程邀请码" }));
  const actions = dialog.getByRole("group", { name: "课程邀请码" });
  const invitation = within(actions);
  await invitation.findByText("旧邀请码已脱敏，可生成新码");
  expect(invitation.getByRole("button", { name: "复制邀请码" })).toBeDisabled();
  fireEvent.click(invitation.getByRole("button", { name: "生成邀请码" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledWith("plain-code-123"));
  expect(await invitation.findByText("plain-code-123")).toBeInTheDocument();
  fireEvent.click(invitation.getByRole("button", { name: "复制邀请码" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledTimes(2));
  expect(await dialog.findByText("邀请码已复制")).toBeVisible();
  expect(writeText).not.toHaveBeenCalledWith("abc***");
  expect(teachingApi.createInvitation).toHaveBeenCalledExactlyOnceWith("c", { valid_days: 30 });
  client.clear();
});

it("copies the existing readable invitation without generating a new one", async () => {
  const active: Invitation = { public_id: "active", course_id: "c", status: "ACTIVE", code: "existing-code", recoverable: true };
  vi.mocked(teachingApi.invitations).mockResolvedValueOnce({ rows: [active], total: 1, page: 1, pageSize: 20 });
  const client = renderEnrollments();
  await screen.findByRole("heading", { name: "课程" });
  fireEvent.click(await screen.findByRole("button", { name: "课程邀请码" }));
  const invitation = within(screen.getByRole("group", { name: "课程邀请码" }));
  expect(await invitation.findByText("existing-code")).toBeInTheDocument();
  expect(invitation.getByRole("button", { name: "重新生成邀请码" })).toBeEnabled();
  fireEvent.click(invitation.getByRole("button", { name: "复制邀请码" }));
  await waitFor(() => expect(writeText).toHaveBeenCalledExactlyOnceWith("existing-code"));
  expect(teachingApi.createInvitation).not.toHaveBeenCalled();
  client.clear();
});

it("opens the roster on the course page and shows stats only when selected", async () => {
  const client = renderEnrollments();
  const trigger = await screen.findByRole("button", { name: "学生名单" });
  trigger.focus();
  fireEvent.click(trigger);
  const dialog = within(screen.getByRole("dialog", { name: "学生名单" }));
  expect(dialog.getByRole("heading", { name: "已入班学生" })).toBeVisible();
  expect(dialog.queryByText("课程容量")).not.toBeInTheDocument();
  fireEvent.click(dialog.getByRole("button", { name: "入班统计" }));
  expect(dialog.getByText("课程容量")).toBeVisible();
  expect(dialog.queryByRole("heading", { name: "已入班学生" })).not.toBeInTheDocument();
  fireEvent.click(dialog.getByRole("button", { name: "关闭" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(trigger).toHaveFocus();
  expect(screen.getByLabelText("当前地址")).toHaveTextContent("/courses/c");
  client.clear();
});

const activeStudent: Enrollment = {
  public_id: "enrollment-1", course_id: "c", student_id: "student-1", student_name: "学生甲",
  student_number: "20240001", status: "ACTIVE", row_version: "9",
};

it("removes an enrolled student and refreshes the roster after the removal succeeds", async () => {
  let members = [activeStudent];
  vi.mocked(teachingApi.enrollments).mockImplementation(async (_courseId, query) => ({
    rows: query?.status === "ACTIVE" ? members : [], total: query?.status === "ACTIVE" ? members.length : 0,
    page: 1, pageSize: 20,
  }));
  vi.mocked(teachingApi.removeEnrollment).mockImplementationOnce(async () => {
    members = [];
    return { ...activeStudent, status: "REMOVED", row_version: "10" };
  });
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "学生名单" }));
  const roster = within(screen.getByRole("dialog", { name: "学生名单" }));
  await roster.findByText("学生甲");
  fireEvent.click(roster.getByRole("button", { name: "移除" }));
  const confirm = within(screen.getByRole("dialog", { name: "移除学生选课？" }));
  fireEvent.click(confirm.getByRole("button", { name: "确认移除" }));
  expect(await screen.findByText("已移除学生")).toBeVisible();
  expect(teachingApi.removeEnrollment).toHaveBeenCalledExactlyOnceWith("c", "enrollment-1", { reason: "教师移除学生" }, "9");
  expect(teachingApi.reviewEnrollment).not.toHaveBeenCalled();
  expect(await roster.findByText("本班还没有学生。")).toBeVisible();
  expect(screen.queryByRole("dialog", { name: "移除学生选课？" })).not.toBeInTheDocument();
  client.clear();
});

it("keeps the student and confirmation available when the removal request fails", async () => {
  vi.mocked(teachingApi.enrollments).mockImplementation(async (_courseId, query) => ({
    rows: query?.status === "ACTIVE" ? [activeStudent] : [], total: query?.status === "ACTIVE" ? 1 : 0,
    page: 1, pageSize: 20,
  }));
  vi.mocked(teachingApi.removeEnrollment).mockRejectedValueOnce({ payload: { message: "移除失败，请重试" } });
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "学生名单" }));
  const roster = within(screen.getByRole("dialog", { name: "学生名单" }));
  await roster.findByText("学生甲");
  fireEvent.click(roster.getByRole("button", { name: "移除" }));
  const confirm = within(screen.getByRole("dialog", { name: "移除学生选课？" }));
  fireEvent.click(confirm.getByRole("button", { name: "确认移除" }));
  expect(await screen.findByText("移除失败，请重试")).toBeVisible();
  expect(within(roster.getByRole("table")).getByText("学生甲")).toBeInTheDocument();
  expect(confirm.getByRole("button", { name: "确认移除" })).toBeEnabled();
  expect(screen.queryByText("已移除学生")).not.toBeInTheDocument();
  client.clear();
});

it("only offers removal for active enrollments in the full application history", async () => {
  vi.mocked(teachingApi.enrollments).mockResolvedValue({
    rows: ["ACTIVE", "PENDING", "REJECTED", "WITHDRAWN", "DROPPED", "REMOVED"].map((status) => ({
      ...activeStudent, public_id: `enrollment-${status}`, student_name: `学生-${status}`, status: status as Enrollment["status"],
    })), total: 6, page: 1, pageSize: 20,
  });
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "学生名单" }));
  const roster = within(screen.getByRole("dialog", { name: "学生名单" }));
  fireEvent.click(roster.getByRole("button", { name: "入班申请" }));
  fireEvent.click(roster.getByRole("button", { name: "全部状态" }));
  await roster.findByText("学生-REMOVED");
  expect(roster.getAllByRole("button", { name: "移除" })).toHaveLength(1);
  expect(roster.getByRole("button", { name: "通过" })).toBeVisible();
  expect(roster.getByRole("button", { name: "拒绝" })).toBeVisible();
  client.clear();
});

it("preserves old invitation deep links and returns to the experiment list on close", async () => {
  const client = renderEnrollments("/courses/c/enrollments#course-invitation");
  const dialog = within(await screen.findByRole("dialog", { name: "课程邀请码" }));
  fireEvent.click(dialog.getByRole("button", { name: "关闭" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("当前地址").textContent).toBe("/courses/c");
  client.clear();
});

it("polls roster precheck and execution, then refreshes the roster and shows failures", async () => {
  const checking: ImportJob = { job_id: "import-1", status: "PRECHECKING" };
  const ready: ImportJob = { ...checking, status: "READY", summary: { total: 2, valid: 1, errors: 1 },
    items: [{ row_no: 3, status: "ERROR", error_code: "USER_NOT_FOUND" }] };
  const done: ImportJob = { ...ready, status: "COMPLETED", summary: { total: 2, succeeded: 1, failed: 1 } };
  vi.mocked(teachingApi.imports.precheck).mockResolvedValue(checking);
  vi.mocked(teachingApi.imports.execute).mockResolvedValue(ready);
  vi.mocked(teachingApi.imports.get).mockResolvedValueOnce(checking).mockResolvedValue(ready);
  const client = renderEnrollments();
  const invalidate = vi.spyOn(client, "invalidateQueries");
  fireEvent.click(await screen.findByRole("button", { name: "学生名单" }));
  const modal = screen.getByRole("dialog", { name: "学生名单" });
  const dialog = within(modal);
  fireEvent.click(dialog.getByRole("button", { name: "添加学生" }));
  fireEvent.change(modal.querySelector('input[type="file"]')!, { target: { files: [new File(["workbook"], "roster.xlsx")] } });
  expect(await dialog.findByText("正在预检名单…")).toBeVisible();
  expect(await dialog.findByText("共 2 人，可导入 1 人。", {}, { timeout: 4000 })).toBeVisible();
  fireEvent.click(dialog.getByText("查看 1 条未通过记录"));
  expect(dialog.getByText("第 3 行：学生账号不存在，请联系管理员创建后重新导入")).toBeVisible();

  vi.mocked(teachingApi.imports.get).mockResolvedValueOnce(ready);
  fireEvent.click(dialog.getByRole("button", { name: "确认导入有效学生" }));
  expect(await dialog.findByText("正在导入学生…")).toBeVisible();
  await waitFor(() => expect(teachingApi.imports.get).toHaveBeenCalledTimes(3));
  vi.mocked(teachingApi.imports.get).mockResolvedValue(done);
  expect(await dialog.findByText(/导入结束：成功 1 人，失败 1 人/, {}, { timeout: 4000 })).toBeVisible();
  expect(invalidate).toHaveBeenCalledWith({ queryKey: ["teaching-courses", "c", "enrollments"] });
  fireEvent.click(dialog.getByRole("button", { name: "查看已入班" }));
  expect(dialog.getByRole("heading", { name: "已入班学生" })).toBeVisible();
  client.clear();
}, 10000);

it.each(["READY", "COMPLETED"] as const)("never exposes account creation or activation actions for a legacy %s import", async (status) => {
  const legacy: ImportJob = {
    job_id: "legacy-import", public_id: "legacy-import", status,
    summary: { total: 1, valid: 1, create: 1, created: 1, succeeded: 1, failed: 0 },
    items: [{ row_no: 2, status: "SUCCEEDED", student_name: "学生甲", student_number: "20240001",
      activation_code: "legacy-activation-secret", activation_expires_at: "2026-12-12T10:00:00Z", activation_can_renew: true }],
  };
  vi.mocked(teachingApi.imports.list).mockResolvedValueOnce([{ public_id: "legacy-import", filename: "旧名单.xlsx", status }]);
  vi.mocked(teachingApi.imports.get).mockResolvedValue(legacy);
  const client = renderEnrollments();
  fireEvent.click(await screen.findByRole("button", { name: "学生名单" }));
  const dialog = within(screen.getByRole("dialog", { name: "学生名单" }));
  fireEvent.click(dialog.getByRole("button", { name: "添加学生" }));
  expect(dialog.getByText(/学生账号统一由管理员创建/)).toBeVisible();
  await dialog.findByRole("option", { name: "旧名单.xlsx" });
  fireEvent.change(dialog.getByRole("combobox"), { target: { value: "legacy-import" } });
  await waitFor(() => expect(teachingApi.imports.get).toHaveBeenCalledWith("c", "legacy-import"));
  if (status === "READY") expect(await dialog.findByText("共 1 人，可导入 1 人。")).toBeVisible();
  else expect(await dialog.findByText(/导入结束：成功 1 人，失败 0 人/)).toBeVisible();
  expect(dialog.queryByText(/待创建账号|查看激活码|新建 1 个账号|legacy-activation-secret/)).not.toBeInTheDocument();
  expect(dialog.queryByRole("button", { name: /复制.*激活码|重新生成激活码/ })).not.toBeInTheDocument();
  client.clear();
});
