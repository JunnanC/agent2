import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { ToastProvider } from "@edu/ui";
import { teachingApi, timetableApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Courses } from "./courses";

vi.mock("@/components/course-invitation", () => ({ CourseInvitation: () => null }));
vi.mock("@edu/api-client", () => ({
  timetableApi: { teaching: vi.fn(async () => ({ term: { public_id: "current" }, terms: [
    { public_id: "spring", name: "春季学期", calendar: { starts_on: "2026-02-20" } },
  ] })) },
  teachingApi: { createCourse: vi.fn(), courses: vi.fn(async ({ page }) => ({ total: 6, rows: page === 1 ? [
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

it.each(["第一学期", "第二学期", "短学期"] as const)("creates courses in the displayed %s calendar and refreshes every course list", async (semester) => {
  const term = { public_id: "fall", code: "CAL-2026-1", name: `2026-2027 学年${semester}`,
    calendar: { starts_on: "2026-09-07", ends_on: "2026-12-27" } };
  vi.mocked(timetableApi.teaching).mockResolvedValueOnce({ term, terms: [term], classes: [], schedules: [] });
  vi.mocked(teachingApi.createCourse).mockResolvedValueOnce({ public_id: "new", title: "新建实验课", term_id: "fall" } as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(keys.teachingCourses({ scope: "agenda" }), []);
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter><Courses /></MemoryRouter></ToastProvider></QueryClientProvider>);
  await screen.findByRole("heading", { name: "当前实验课" });
  await waitFor(() => expect(client.getQueryData(keys.teachingTimetable())).toMatchObject({ term }));
  fireEvent.click(screen.getByRole("button", { name: "新建课程" }));
  expect(screen.getByLabelText("学期开始日期")).toHaveValue("2026-09-07");
  expect(screen.getByLabelText("学期结束日期")).toHaveValue("2026-12-27");
  fireEvent.change(screen.getByLabelText(/课程名称/), { target: { value: "新建实验课" } });
  fireEvent.click(screen.getByRole("button", { name: "创建课程" }));
  await waitFor(() => expect(teachingApi.createCourse).toHaveBeenCalledWith(expect.objectContaining({
    title: "新建实验课", academic_term: { academic_year: 2026, semester, ...term.calendar },
    schedules: [expect.objectContaining({ weekday: 1, start_period: 1, end_period: 2 })],
  })));
  await waitFor(() => expect(client.getQueryState(keys.teachingCourses({ scope: "agenda" }))?.isInvalidated).toBe(true));
  client.clear();
});
