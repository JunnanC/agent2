import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@edu/ui";
import { Courses } from "./courses";

vi.mock("@/components/course-invitation", () => ({ CourseInvitation: () => null }));
vi.mock("@edu/api-client", () => ({
  timetableApi: { teaching: vi.fn(async () => ({ term: { public_id: "current" }, terms: [
    { public_id: "spring", name: "春季学期", calendar: { starts_on: "2026-02-20" } },
  ] })) },
  teachingApi: { courses: vi.fn(async ({ page }) => ({ total: 6, rows: page === 1 ? [
    { public_id: "1", title: "当前实验课", term_id: "current", term_name: "Legacy Current Term", teaching_start: "2026-10-01" },
    { public_id: "2", title: "数据结构", term_id: "fall", term_name: "2025-2026 学年第一学期（秋冬）" },
  ] : [
    { public_id: "3", title: "算法实践", term_id: "spring" },
    { public_id: "4", title: "下学年实验课", term_id: "future", term_name: "2027-2028 学年第一学期" },
    { public_id: "5", title: "未标注课程" },
    { public_id: "6", title: "同学期的另一门实验课", term_id: "current", term_name: "Legacy Current Term" },
  ] })) },
}));
afterEach(cleanup);

it("defaults to the current academic year and groups all course pages into their terms", async () => {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter><Courses /></MemoryRouter></ToastProvider></QueryClientProvider>);
  expect(await screen.findByRole("heading", { name: "当前实验课" })).toBeVisible();
  const year = screen.getByRole("combobox", { name: "学年" });
  expect(year).toHaveValue("2026");
  expect(screen.getByText("同学期的另一门实验课")).toBeVisible();
  expect(screen.queryByText("下学年实验课")).not.toBeInTheDocument();
  fireEvent.change(year, { target: { value: "2025" } });
  expect(screen.getByRole("heading", { name: /第一学期/ })).toBeVisible();
  expect(screen.getByRole("heading", { name: /春季学期/ })).toBeVisible();
  expect(screen.getByText("数据结构")).toBeVisible();
  expect(screen.getByText("算法实践")).toBeVisible();
  fireEvent.change(screen.getByLabelText("搜索课程"), { target: { value: "算法" } });
  expect(screen.queryByText("数据结构")).not.toBeInTheDocument();
  expect(screen.getByText("算法实践")).toBeVisible();
  fireEvent.change(screen.getByLabelText("搜索课程"), { target: { value: "" } });
  fireEvent.change(year, { target: { value: "0" } });
  expect(screen.getByText("未标注课程")).toBeVisible();
  client.clear();
});
