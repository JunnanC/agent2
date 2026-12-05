import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it } from "vitest";
import type { TimetableSchedule, TimetableTerm } from "@edu/api-client";
import { StudentWeekTimetable } from "./student-week-timetable";

import { occursOn } from "@/lib/timetable-display";

afterEach(cleanup);
const term: TimetableTerm = { public_id: "term", code: "TERM", name: "秋季", calendar: { starts_on: "2026-11-02", ends_on: "2026-12-02" } };
const slot: TimetableSchedule = { source: "PLATFORM", class_type: "TEACHING", course_id: "course-1", course_title: "算法分析", course_code: "ALGO",
  term_id: "term", weekday: 1, start_period: 1, end_period: 2, week_start: 1, week_end: 16, week_parity: "ALL", classroom: "A201", instructor_name: "王老师" };

it("按学期边界、周次范围和单双周筛选；无校历时保留常规规则", () => {
  const date = (key: string) => new Date(`${key}T12:00:00`);
  expect(occursOn({ ...slot, week_parity: "ODD" }, date("2026-11-30"), term)).toBe(true);
  expect(occursOn({ ...slot, week_parity: "EVEN" }, date("2026-11-30"), term)).toBe(false);
  expect(occursOn({ ...slot, week_end: 4 }, date("2026-11-30"), term)).toBe(false);
  expect(occursOn(slot, date("2026-10-26"), term)).toBe(false);
  expect(occursOn(slot, date("2026-12-03"), term)).toBe(false);
  expect(occursOn({ ...slot, ends_on: "2026-11-20" }, date("2026-11-30"), term)).toBe(false);
  expect(occursOn({ ...slot, starts_on: "2026-12-01" }, date("2026-11-30"), term)).toBe(false);
  expect(occursOn({ ...slot, week_parity: "EVEN" }, date("2026-11-30"))).toBe(true);
});

it("按星期与节次放置课程，保留周末、非常规节次、同格多课与外部课程", () => {
  render(<MemoryRouter><StudentWeekTimetable selected={new Date("2026-11-30T12:00:00")} slots={[
    slot, { ...slot, course_id: "course-2", course_title: "并行课程" },
    { ...slot, course_id: null, source: "IMPORTED", class_type: "EXTERNAL", course_title: "校外实践", weekday: 7, start_period: 11, end_period: 12 },
  ]} /></MemoryRouter>);
  expect(screen.getByRole("columnheader", { name: /周一\s*11\/30/ })).toHaveClass("is-selected");
  expect(screen.getByRole("columnheader", { name: /周日\s*12\/6/ })).toBeInTheDocument();
  const firstRow = screen.getByRole("rowheader", { name: "1–2 节" }).closest('[role="row"]')!;
  const monday = within(firstRow as HTMLElement).getAllByRole("cell")[0]!;
  expect(within(monday).getAllByRole("link")).toHaveLength(2);
  const lastRow = screen.getByRole("rowheader", { name: "11–12 节" }).closest('[role="row"]')!;
  expect(within(within(lastRow as HTMLElement).getAllByRole("cell")[6]!).getByText("校外实践")).toBeInTheDocument();
  expect(screen.queryByRole("link", { name: /校外实践/ })).not.toBeInTheDocument();
});

it("课程色块跳转到课程详情，周次无课程时保留网格", () => {
  render(<MemoryRouter><Routes><Route path="/" element={<StudentWeekTimetable term={term} selected={new Date("2026-11-30T12:00:00")} slots={[slot]} />} />
    <Route path="/courses/course-1" element={<p>课程详情</p>} /></Routes></MemoryRouter>);
  fireEvent.click(screen.getByRole("link", { name: /算法分析，周一/ }));
  expect(screen.getByText("课程详情")).toBeInTheDocument();
  cleanup();
  render(<MemoryRouter><StudentWeekTimetable term={term} selected={new Date("2026-12-07T12:00:00")} slots={[slot]} /></MemoryRouter>);
  expect(screen.getByRole("table", { name: "学期周课表" })).toBeInTheDocument();
  expect(screen.getByText("所选教学周没有排课。")).toBeInTheDocument();
  expect(screen.queryByRole("link")).not.toBeInTheDocument();
});
