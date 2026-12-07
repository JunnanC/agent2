import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { teachingApi, type ExtensionRequest } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { ExtensionRequests } from "./extension-requests";

vi.mock("@edu/api-client", () => ({ teachingApi: { extensionRequests: vi.fn(), decideExtension: vi.fn() } }));
const pending: ExtensionRequest = {
  public_id: "request", task_id: "task", requested_by: "student", student_name: "张同学",
  student_number: "20261207", publication_title: "排序实验", created_at: "2026-12-07T08:00:00Z",
  original_deadline: "2026-12-10T15:59:00Z", requested_deadline: "2026-12-15T15:59:00Z",
  reason: "需要补充运行结果", status: "PENDING", effective_deadline: null, row_version: 2, decisions: [],
};
beforeEach(() => {
  vi.mocked(teachingApi.extensionRequests).mockResolvedValue({ rows: [pending], total: 1, page: 1, pageSize: 20 });
});
afterEach(() => { cleanup(); vi.resetAllMocks(); });
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><ExtensionRequests courseId="course" /></ToastProvider></QueryClientProvider>);
  return client;
}

it.each(["APPROVE", "REJECT"] as const)("reviews an extension with version and refreshes the queue (%s)", async decision => {
  vi.mocked(teachingApi.decideExtension).mockImplementation(async () => {
    vi.mocked(teachingApi.extensionRequests).mockResolvedValue({ rows: [], total: 0, page: 1, pageSize: 20 });
    return { ...pending, status: decision === "APPROVE" ? "APPROVED" : "REJECTED" };
  });
  const client = show();
  expect(screen.getByRole("group", { name: "筛选延期申请" })).toBeVisible();
  fireEvent.click(await screen.findByRole("button", { name: "审核延期" }));
  expect(screen.getByRole("form", { name: "审核延期申请" })).toHaveTextContent("排序实验");
  fireEvent.change(screen.getByLabelText("审批备注（选填）"), { target: { value: "请按期完成" } });
  fireEvent.click(screen.getByRole("button", { name: decision === "APPROVE" ? "批准延期" : "拒绝延期" }));
  await waitFor(() => expect(teachingApi.decideExtension).toHaveBeenCalledWith("course", "request", {
    decision, reason: "请按期完成",
  }, 2));
  expect(await screen.findByText("当前没有待审核的延期申请。")).toBeVisible();
  expect(screen.queryByRole("form")).not.toBeInTheDocument();
  client.clear();
});

it("keeps the review context after failure and blocks a stale second decision", async () => {
  vi.mocked(teachingApi.decideExtension).mockImplementation(async () => {
    vi.mocked(teachingApi.extensionRequests).mockResolvedValue({ rows: [{ ...pending, status: "REJECTED", row_version: 3 }], total: 1, page: 1, pageSize: 20 });
    throw new Error("资源版本已更新，请刷新后重试");
  });
  const client = show();
  fireEvent.click(await screen.findByRole("button", { name: "审核延期" }));
  fireEvent.change(screen.getByLabelText("审批备注（选填）"), { target: { value: "保留备注" } });
  fireEvent.click(screen.getByRole("button", { name: "批准延期" }));
  expect(await screen.findByText("申请状态已更新，请取消后重新选择申请。")).toBeVisible();
  expect(screen.getByLabelText("审批备注（选填）")).toHaveValue("保留备注");
  expect(screen.getByRole("button", { name: "批准延期" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "拒绝延期" })).toBeDisabled();
  client.clear();
});

it("shows all decisions and can retry loading the queue", async () => {
  vi.mocked(teachingApi.extensionRequests).mockRejectedValueOnce(new Error("网络不可用"));
  const client = show();
  fireEvent.click(await screen.findByRole("button", { name: "重试" }));
  expect(await screen.findByRole("button", { name: "审核延期" })).toBeVisible();
  vi.mocked(teachingApi.extensionRequests).mockResolvedValue({ rows: [{ ...pending, status: "APPROVED", decisions: [{
    public_id: "decision", decision: "APPROVE", reason: "已核实", created_at: "2026-12-07T09:00:00Z",
  }] }], total: 1, page: 1, pageSize: 20 });
  fireEvent.click(screen.getByRole("button", { name: "全部状态" }));
  expect(await screen.findByText("已批准")).toBeVisible();
  expect(screen.getByText(/批准于.*已核实/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "审核延期" })).not.toBeInTheDocument();
  client.clear();
});
