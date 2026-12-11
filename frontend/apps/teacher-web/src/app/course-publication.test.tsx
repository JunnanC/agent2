import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { teachingApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { CourseOverview } from "./course-layout";

vi.mock("@edu/api-client", () => ({ teachingApi: {
  course: vi.fn(), publications: vi.fn(), enrollments: vi.fn(), publishPublication: vi.fn(),
}, assessmentPartsApi: { reports: vi.fn() } }));
let client: QueryClient;
beforeEach(() => {
  vi.resetAllMocks();
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  vi.mocked(teachingApi.course).mockResolvedValue({ status: "PUBLISHED", title: "Python 教学班" } as never);
  vi.mocked(teachingApi.publications).mockResolvedValue({ rows: [{ public_id: "pub", title: "部分学生实验",
    status: "DRAFT", row_version: "2", allowed_actions: ["publish"] }], total: 1 } as never);
  vi.mocked(teachingApi.enrollments).mockResolvedValue({ rows: [
    { public_id: "en-1", student_name: "张三", student_number: "001201", status: "ACTIVE" },
    { public_id: "en-2", student_name: "李四", student_number: "001202", status: "ACTIVE" },
    { public_id: "en-3", student_name: "王五", student_number: "001203", status: "ACTIVE" },
  ], total: 3 } as never);
  vi.mocked(teachingApi.publishPublication).mockResolvedValue({ status: "PUBLISHED" } as never);
});
afterEach(() => { cleanup(); client.clear(); });
function show() {
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/course"]}>
    <Routes><Route path="/courses/:courseId" element={<CourseOverview />} /></Routes>
  </MemoryRouter></ToastProvider></QueryClientProvider>);
}

it("the main course publish action waits for a searched, explicit student selection", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "发布" }));
  await screen.findByRole("checkbox", { name: "选择张三" });
  expect(teachingApi.publishPublication).not.toHaveBeenCalled();
  fireEvent.change(screen.getByRole("textbox", { name: "搜索学生" }), { target: { value: "001202" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "选择李四" }));
  fireEvent.click(screen.getByRole("button", { name: "发布给 1 名学生" }));
  await waitFor(() => expect(teachingApi.publishPublication).toHaveBeenCalledWith("course", "pub", "2", ["en-2"], expect.any(String)));
});

it("cancelling the course publication dialog sends no publication command", async () => {
  show();
  fireEvent.click(await screen.findByRole("button", { name: "发布" }));
  await screen.findByRole("checkbox", { name: "选择张三" });
  fireEvent.click(screen.getByRole("button", { name: "一键全选" }));
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(screen.queryByRole("dialog", { name: "选择实验学生" })).not.toBeInTheDocument();
  expect(teachingApi.publishPublication).not.toHaveBeenCalled();
});
