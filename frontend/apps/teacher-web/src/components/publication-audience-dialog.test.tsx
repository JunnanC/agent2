import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { teachingApi, type Enrollment } from "@edu/api-client";
import { PublicationAudienceDialog } from "./publication-audience-dialog";

vi.mock("@edu/api-client", () => ({ teachingApi: { enrollments: vi.fn() } }));
const students = ["张三", "李四", "王五"].map((name, index) => ({
  public_id: `en-${index + 1}`, student_id: `student-${index + 1}`,
  student_name: name, student_number: `00120${index + 1}`, status: "ACTIVE",
})) as Enrollment[];
let client: QueryClient;
beforeEach(() => {
  vi.resetAllMocks();
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.mocked(teachingApi.enrollments).mockImplementation(async (_courseId, query) => ({
    rows: query?.page === 2 ? students.slice(2) : students.slice(0, 2), total: 3, page: query?.page ?? 1, pageSize: 2,
  }));
});
afterEach(() => { cleanup(); client.clear(); });
async function show(busy = false) {
  const confirm = vi.fn(), close = vi.fn();
  const view = render(<QueryClientProvider client={client}><PublicationAudienceDialog
    courseId="course" open busy={busy} onConfirm={confirm} onClose={close} /></QueryClientProvider>);
  await screen.findByRole("checkbox", { name: "选择王五" });
  return { confirm, close, view };
}

it("loads every active-enrollment page and requires an explicit selection", async () => {
  await show();
  expect(teachingApi.enrollments).toHaveBeenCalledWith("course", { status: "ACTIVE", page: 2 });
  expect(screen.getByRole("button", { name: "发布给 0 名学生" })).toBeDisabled();
  expect(screen.getByText("已选 0 / 3 人")).toBeVisible();
});

it("searches names and leading-zero student numbers while retaining selections outside the search", async () => {
  const { confirm } = await show();
  fireEvent.click(screen.getByRole("checkbox", { name: "选择张三" }));
  fireEvent.change(screen.getByRole("textbox", { name: "搜索学生" }), { target: { value: "001202" } });
  expect(screen.queryByRole("checkbox", { name: "选择张三" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("checkbox", { name: "选择李四" }));
  fireEvent.change(screen.getByRole("textbox", { name: "搜索学生" }), { target: { value: "张三" } });
  expect(screen.getByRole("checkbox", { name: "选择张三" })).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "发布给 2 名学生" }));
  expect(confirm).toHaveBeenCalledWith(["en-1", "en-2"]);
});

it("selects and clears the entire class with the one-click button", async () => {
  const { confirm } = await show();
  fireEvent.click(screen.getByRole("button", { name: "一键全选" }));
  fireEvent.click(screen.getByRole("button", { name: "发布给 3 名学生" }));
  expect(confirm).toHaveBeenCalledWith(["en-1", "en-2", "en-3"]);
  fireEvent.click(screen.getByRole("button", { name: "取消全选" }));
  expect(screen.getByRole("button", { name: "发布给 0 名学生" })).toBeDisabled();
});

it("limits table select-all to search results without selecting hidden students", async () => {
  const { confirm } = await show();
  fireEvent.click(screen.getByRole("checkbox", { name: "选择张三" }));
  fireEvent.change(screen.getByRole("textbox", { name: "搜索学生" }), { target: { value: "李四" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "选择当前搜索结果" }));
  fireEvent.click(screen.getByRole("button", { name: "发布给 2 名学生" }));
  expect(confirm).toHaveBeenCalledWith(["en-1", "en-2"]);
  expect(screen.queryByRole("button", { name: "发布给 3 名学生" })).not.toBeInTheDocument();
});

it("locks selection, search and dismissal while publishing", async () => {
  const { close, confirm } = await show(true);
  expect(screen.getByRole("textbox", { name: "搜索学生" })).toBeDisabled();
  expect(screen.getByRole("checkbox", { name: "选择张三" })).toBeDisabled();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(close).not.toHaveBeenCalled();
  expect(confirm).not.toHaveBeenCalled();
});

it("shows a retryable loading failure without permitting publication", async () => {
  vi.mocked(teachingApi.enrollments).mockRejectedValueOnce(new Error("网络中断"));
  render(<QueryClientProvider client={client}><PublicationAudienceDialog courseId="course" open onConfirm={vi.fn()} onClose={vi.fn()} /></QueryClientProvider>);
  await waitFor(() => expect(screen.getByRole("button", { name: "发布给 0 名学生" })).toBeDisabled());
  fireEvent.click(await screen.findByRole("button", { name: "重试" }));
  expect(await screen.findByRole("checkbox", { name: "选择王五" })).toBeVisible();
});
