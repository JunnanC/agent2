import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { request, ApiError } from "@edu/auth-client";
import Console from "./Console";

vi.mock("../app/session", () => ({ useSession: () => ({ me: { display_name: "管理" } }) }));
vi.mock("../lib/recent-auth", () => ({ useRecentAuthGuard: () => ({ intercept: () => false }) }));
vi.mock("@edu/auth-client", async (original) => {
  const actual = await original<typeof import("@edu/auth-client")>();
  return { ...actual, request: vi.fn(async (path: string) => {
    let data: unknown = [];
    if (path === "/platform/users") data = [
      { public_id: "student-1", display_name: "学生甲", student_number: "20260001", username: "student-one", email: "one@example.edu", account_status: "ACTIVE", row_version: 4 },
      { public_id: "student-2", display_name: "学生乙", student_number: "20260002", username: "student-two", email: "two@example.edu", account_status: "DISABLED", row_version: 2 },
      { public_id: "teacher-1", display_name: "教师甲", username: "teacher", email: "teacher@example.edu", account_status: "ACTIVE" },
      { public_id: "teacher-pending", display_name: "待审教师", username: "pending", email: "pending@example.edu", account_status: "ACTIVE", row_version: 9 },
    ];
    if (path === "/platform/teacher-qualifications") data = [
      { public_id: "qual-1", user_id: "teacher-1", status: "ACTIVE", row_version: 2 },
      { public_id: "qual-pending", user_id: "teacher-pending", status: "PENDING", row_version: 3, user_row_version: 9 },
    ];
    if (path === "/platform/courses") data = [
      { public_id: "course-1", title: "数据结构", code: "CS-A", status: "PUBLISHED", owner_id: "teacher-1", teaching_staff_ids: ["teacher-1"], active_enrollment_count: 1, term_name: "2026 秋", term_id: "term-1" },
      { public_id: "course-2", title: "高级语言程序设计", code: "CS-B", status: "PUBLISHED" },
      { public_id: "course-3", title: "操作系统", code: "CS-C", status: "DRAFT" },
      ...["体育1", "大学物理实验", "高等数学1-1", "线性代数", "大学英语(一)"].map((title, index) => ({
        public_id: `general-${index}`, title, code: `GE-${index}`, status: "CLOSED",
      })),
    ];
    if (path === "/platform/administrative-classes") data = [{ public_id: "class-1", name: "班级甲", code: "CLASS-A", status: "ACTIVE" }];
    if (path === "/platform/resource-profiles") data = [{ public_id: "profile-1", code: "STD-512M", name: "标准 0.5 核 / 512 MB", runtime_type: "CONTAINER", status: "ACTIVE", cpu_millicores: 500, memory_mb: 512, disk_gb: 2, network_mode: "DENY_ALL", row_version: 3 }];
    if (path.endsWith("/members")) data = { class: { name: "班级甲" }, members: [{ public_id: "m-1", student_id: "student-1", student_name: "学生甲", student_number: "20260001", account_status: "ACTIVE" }] };
    if (path.endsWith("/overview")) data = { runtime: { status: "HEALTHY" } };
    return { data, meta: { total: Array.isArray(data) ? data.length : 0 } };
  }) };
});
afterEach(() => { cleanup(); vi.unstubAllGlobals(); });
beforeEach(() => {
  HTMLDialogElement.prototype.showModal = vi.fn(function (this: HTMLDialogElement) { this.open = true; });
  HTMLDialogElement.prototype.close = vi.fn(function (this: HTMLDialogElement) { this.open = false; });
});
function show(path: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><MemoryRouter initialEntries={[path]}><Console /></MemoryRouter></QueryClientProvider>);
  return client;
}
it("opens health and usage tabs from overview and supports the browser URL", async () => {
  const client = show("/");
  fireEvent.click(await screen.findByRole("button", { name: "全部 →" }));
  expect(await screen.findByRole("button", { name: "健康状态" })).toHaveClass("active");
  fireEvent.click(screen.getByRole("button", { name: "资源占用" }));
  expect(screen.getByRole("button", { name: "资源占用" })).toHaveClass("active");
  expect(screen.queryByText(/学生编辑不创建常驻实例/)).not.toBeInTheDocument();
  client.clear();
});

it("searches student accounts and submits a versioned disable action", async () => {
  const client = show("/students");
  expect(await screen.findByText("学生甲")).toBeInTheDocument();
  expect(screen.getByText("按文件批量创建学生账号")).toBeInTheDocument();
  expect(screen.getByText("学生乙")).toBeInTheDocument();
  expect(screen.queryByText("批量创建学生账号")).not.toBeInTheDocument();
  expect(screen.queryByText("班级甲")).not.toBeInTheDocument();
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "20260001" } });
  expect(screen.queryByText("学生乙")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "禁用账号" }));
  fireEvent.change(screen.getByLabelText("操作原因"), { target: { value: "测试账号禁用" } });
  fireEvent.click(screen.getByRole("button", { name: "确认禁用" }));
  await waitFor(() => expect(vi.mocked(request)).toHaveBeenCalledWith("/platform/users/student-1", expect.objectContaining({
    method: "PATCH", ifMatch: "4", body: { account_status: "DISABLED", reason: "测试账号禁用" },
  })));
  client.clear();
});

it("navigates teacher to courses to roster and back without a course navigation entry", async () => {
  const client = show("/teachers");
  fireEvent.click(await screen.findByRole("button", { name: "教师甲" }));
  expect(await screen.findByRole("heading", { name: "教师甲的课程" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "课程" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "数据结构" }));
  expect(await screen.findByText("学生甲")).toBeInTheDocument();
  expect(screen.getByText("批量导入课程学生")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "教师甲的课程" }));
  expect(await screen.findByRole("button", { name: "数据结构" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "教师列表" }));
  expect(await screen.findByRole("button", { name: "教师甲" })).toBeInTheDocument();
  client.clear();
});

it("opens a teacher course roster directly from its URL", async () => {
  const client = show("/teachers?teacher=teacher-1&course=course-1");
  expect(await screen.findByText("学生甲")).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "数据结构" })).toBeInTheDocument();
  client.clear();
});

it("shows pending qualification separately and approves with user version and idempotency", async () => {
  const client = show("/teachers");
  expect(await screen.findByText("待审核 1 位")).toBeInTheDocument();
  expect(screen.getByText("待审核", { selector: "span.status" })).toBeInTheDocument();
  expect(screen.getByText("已通过", { selector: "span.status" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "通过审核" }));
  fireEvent.change(screen.getByLabelText("审核原因"), { target: { value: "已核实教师信息" } });
  fireEvent.click(screen.getByRole("button", { name: "确认通过" }));
  await waitFor(() => expect(vi.mocked(request)).toHaveBeenCalledWith(
    "/platform/users/teacher-pending/teacher-qualification", expect.objectContaining({
      method: "POST", ifMatch: "9", idempotencyKey: expect.any(String), body: { reason: "已核实教师信息" },
    }),
  ));
  expect(await screen.findByText("教师资格已通过，可登录教师门户")).toBeInTheDocument();
  client.clear();
});

it("filters pending teachers and rejects using the qualification version", async () => {
  const client = show("/teachers?qualification=PENDING");
  expect(await screen.findByRole("button", { name: "待审教师" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "教师甲" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "拒绝申请" }));
  fireEvent.change(screen.getByLabelText("审核原因"), { target: { value: "资料不完整" } });
  fireEvent.click(screen.getByRole("button", { name: "确认拒绝" }));
  await waitFor(() => expect(vi.mocked(request)).toHaveBeenCalledWith(
    "/platform/teacher-qualifications/qual-pending", expect.objectContaining({
      method: "PATCH", ifMatch: "3", body: { status: "REJECTED", reason: "资料不完整" },
    }),
  ));
  expect(await screen.findByText("教师申请已拒绝")).toBeInTheDocument();
  client.clear();
});

it("links the overview pending reminder to the review queue", async () => {
  const client = show("/");
  await screen.findByText("1 位教师待审核");
  fireEvent.click(screen.getByRole("button", { name: "查看" }));
  expect(await screen.findByRole("button", { name: "通过审核" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "教师甲" })).not.toBeInTheDocument();
  client.clear();
});

it("keeps a failed review pending and preserves its reason for retry", async () => {
  const client = show("/teachers?qualification=PENDING");
  fireEvent.click(await screen.findByRole("button", { name: "通过审核" }));
  fireEvent.change(screen.getByLabelText("审核原因"), { target: { value: "已核实教师资料" } });
  vi.mocked(request).mockRejectedValueOnce(new ApiError({ status: 412, url: "review", method: "POST",
    kind: "conflict", payload: { code: "ROW_VERSION_CONFLICT", message: "数据已变更" },
  }));
  fireEvent.click(screen.getByRole("button", { name: "确认通过" }));
  expect(await screen.findByText("数据已被其他操作更新，请关闭弹窗并刷新列表后重试")).toBeInTheDocument();
  expect(screen.getByLabelText("审核原因")).toHaveValue("已核实教师资料");
  expect(screen.getByText("待审核", { selector: "span.status" })).toBeInTheDocument();
  client.clear();
});

it.each([true, false])("opens and submits teacher review without randomUUID (approve=%s)", async (approve) => {
  // LAN HTTP origins do not expose the secure-context-only randomUUID API.
  vi.stubGlobal("crypto", {});
  const client = show("/teachers?qualification=PENDING");
  fireEvent.click(await screen.findByRole("button", { name: approve ? "通过审核" : "拒绝申请" }));
  expect(await screen.findByRole("heading", { name: approve ? "通过教师审核" : "拒绝教师申请" })).toBeInTheDocument();
  fireEvent.change(screen.getByLabelText("审核原因"), { target: { value: "审核资料" } });
  fireEvent.click(screen.getByRole("button", { name: approve ? "确认通过" : "确认拒绝" }));
  await waitFor(() => expect(vi.mocked(request)).toHaveBeenCalledWith(
    approve ? "/platform/users/teacher-pending/teacher-qualification" : "/platform/teacher-qualifications/qual-pending",
    expect.objectContaining(approve ? { method: "POST", idempotencyKey: expect.any(String), body: { reason: "审核资料" } }
      : { method: "PATCH", body: { status: "REJECTED", reason: "审核资料" } }),
  ));
  expect(await screen.findByText(approve ? "教师资格已通过，可登录教师门户" : "教师申请已拒绝")).toBeInTheDocument();
  client.clear();
});

it("lets an administrator add and retire judge resource profiles", async () => {
  const client = show("/profiles");
  expect(await screen.findByText("标准 0.5 核 / 512 MB")).toBeInTheDocument();
  expect(screen.getByText("0.5 核 / 512 MB")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "新增规格" }));
  fireEvent.change(screen.getByLabelText("规格名称"), { target: { value: "加强 1 核 / 1 GB" } });
  fireEvent.change(screen.getByLabelText("规格编码"), { target: { value: "LARGE-1G" } });
  fireEvent.change(screen.getByLabelText("CPU（核）"), { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("内存（MB）"), { target: { value: "1024" } });
  fireEvent.change(screen.getByLabelText("磁盘（GB）"), { target: { value: "2" } });
  fireEvent.change(screen.getByLabelText("变更原因"), { target: { value: "补充大作业档位" } });
  fireEvent.click(screen.getByText("保存规格"));
  await waitFor(() =>
    expect(vi.mocked(request)).toHaveBeenCalledWith("/platform/resource-profiles", expect.objectContaining({
      method: "POST",
      body: expect.objectContaining({ code: "LARGE-1G", cpu_millicores: 1000, memory_mb: 1024, network_mode: "DENY_ALL" }),
    })),
  );

  fireEvent.click(screen.getByRole("button", { name: "停用" }));
  fireEvent.change(screen.getByLabelText("变更原因"), { target: { value: "下线该档位" } });
  fireEvent.click(screen.getByText("停用规格"));
  await waitFor(() =>
    expect(vi.mocked(request)).toHaveBeenCalledWith("/platform/resource-profiles/profile-1/retire", expect.objectContaining({
      method: "POST",
      ifMatch: 3,
      body: { reason: "下线该档位" },
    })),
  );
  client.clear();
});

it("折叠后只通过品牌按钮展开，不保留独立箭头", async () => {
  const client = show("/");
  for (let cycle = 0; cycle < 2; cycle++) {
    fireEvent.click(screen.getByRole("button", { name: "收起导航" }));
    expect(document.querySelector(".side-nav-shell")).toHaveClass("nav-collapsed");
    const brand = screen.getByRole("button", { name: "展开导航" });
    expect(brand).toHaveClass("brand-expand");
    expect(brand.querySelector("svg")).toBeInTheDocument();
    expect(brand).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(brand);
    expect(document.querySelector(".side-nav-shell")).not.toHaveClass("nav-collapsed");
    expect(screen.queryByRole("button", { name: "展开导航" })).not.toBeInTheDocument();
  }
  client.clear();
});
