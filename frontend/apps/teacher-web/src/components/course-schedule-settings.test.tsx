import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { teachingApi, timetableApi, type CourseTimetableData, type EditableCourseSchedule } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { ToastProvider } from "@edu/ui";
import { ApiError } from "@edu/auth-client";
import { CourseLayout } from "@/app/course-layout";
import { CourseScheduleSettings } from "./course-schedule-settings";

vi.mock("@edu/api-client", () => ({
  timetableApi: { teachingCourse: vi.fn(), setCourseScheduleWeeks: vi.fn() },
  teachingApi: { course: vi.fn(), publications: vi.fn() },
}));

const term = { public_id: "fall", code: "CAL-2026", name: "2026-2027 学年第一学期",
  calendar: { starts_on: "2026-09-07", ends_on: "2026-12-27" } };
const first: EditableCourseSchedule = { public_id: "slot-mon", row_version: 3, source: "PLATFORM", class_type: "TEACHING",
  course_id: "course", course_code: "ALGO", course_title: "算法分析", term_id: "fall", weekday: 1,
  start_period: 1, end_period: 2, week_start: 1, week_end: 16, week_parity: "ALL", classroom: "教1-302", instructor_name: "王老师" };
const second: EditableCourseSchedule = { ...first, public_id: "slot-thu", weekday: 4, start_period: 3, end_period: 4 };
let data: CourseTimetableData;

beforeEach(() => {
  vi.resetAllMocks();
  HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  HTMLDialogElement.prototype.close = function () { this.open = false; };
  data = { term, can_edit: true, schedules: [first, second] };
  vi.mocked(timetableApi.teachingCourse).mockImplementation(async () => data);
  vi.mocked(timetableApi.setCourseScheduleWeeks).mockImplementation(async (_, id, weeks) => {
    const saved = { ...data.schedules.find(slot => slot.public_id === id)!, ...weeks, row_version: 4 };
    data = { ...data, schedules: data.schedules.map(slot => slot.public_id === id ? saved : slot) };
    return saved;
  });
});
afterEach(cleanup);

function setup(entry = false) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  client.setQueryData(keys.teachingTimetable("fall"), { schedules: [first, second] });
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter initialEntries={["/courses/course"]}>
    {entry ? <Routes><Route path="/courses/:courseId" element={<CourseLayout><p>课程实验</p></CourseLayout>} /></Routes>
      : <CourseScheduleSettings courseId="course" />}
  </MemoryRouter></ToastProvider></QueryClientProvider>);
  return client;
}

it("opens week settings from course management and saves one slot with its version", async () => {
  vi.mocked(teachingApi.course).mockResolvedValue({ public_id: "course", title: "算法分析" } as never);
  vi.mocked(teachingApi.publications).mockResolvedValue({ rows: [], total: 0 } as never);
  const client = setup(true);
  fireEvent.click(await screen.findByRole("button", { name: "教学班管理" }));
  fireEvent.click(screen.getByRole("button", { name: /上课时间/ }));
  const monday = within(await screen.findByRole("region", { name: "周一第1至2节" }));
  const thursday = within(screen.getByRole("region", { name: "周四第3至4节" }));
  fireEvent.change(monday.getByLabelText("开始周"), { target: { value: "2" } });
  fireEvent.change(monday.getByLabelText("结束周"), { target: { value: "14" } });
  fireEvent.change(monday.getByLabelText("授课周"), { target: { value: "EVEN" } });
  fireEvent.click(monday.getByRole("button", { name: "保存此时段" }));
  await waitFor(() => expect(timetableApi.setCourseScheduleWeeks).toHaveBeenCalledWith("course", "slot-mon", {
    week_start: 2, week_end: 14, week_parity: "EVEN",
  }, 3));
  expect(await screen.findByText("上课时间已保存，课表已同步更新")).toBeInTheDocument();
  expect(thursday.getByLabelText("开始周")).toHaveValue(1);
  await waitFor(() => expect(client.getQueryState(keys.teachingTimetable("fall"))?.isInvalidated).toBe(true));
  expect(client.getQueryData<CourseTimetableData>(keys.teachingCourseTimetable("course"))?.schedules[0]).toMatchObject({
    week_start: 2, week_end: 14, week_parity: "EVEN", row_version: 4,
  });
  client.clear();
});

it("rejects invalid ranges and parity and preserves edits on a failed save", async () => {
  vi.mocked(timetableApi.setCourseScheduleWeeks).mockRejectedValue(new ApiError({
    status: 412, url: "/timetable/slot-mon", method: "PUT", kind: "conflict",
    payload: { code: "ROW_VERSION_CONFLICT", message: "排课已被修改，请重新读取" },
  }));
  const client = setup();
  const row = within(await screen.findByRole("region", { name: "周一第1至2节" }));
  fireEvent.change(row.getByLabelText("开始周"), { target: { value: "20" } });
  expect(row.getByRole("button", { name: "保存此时段" })).toBeDisabled();
  fireEvent.change(row.getByLabelText("开始周"), { target: { value: "4" } });
  fireEvent.change(row.getByLabelText("结束周"), { target: { value: "4" } });
  fireEvent.change(row.getByLabelText("授课周"), { target: { value: "ODD" } });
  expect(row.getByText("周次范围内没有符合单双周的教学周。")).toBeInTheDocument();
  expect(row.getByRole("button", { name: "保存此时段" })).toBeDisabled();
  fireEvent.change(row.getByLabelText("结束周"), { target: { value: "15" } });
  fireEvent.click(row.getByRole("button", { name: "保存此时段" }));
  expect(await row.findByRole("alert")).toHaveTextContent("排课已被修改");
  expect(row.getByLabelText("开始周")).toHaveValue(4);
  expect(row.getByLabelText("结束周")).toHaveValue(15);
  expect(row.getByLabelText("授课周")).toHaveValue("ODD");
  client.clear();
});

it("shows read-only schedules and an honest empty state", async () => {
  data = { ...data, can_edit: false };
  const client = setup();
  expect(await screen.findByText(/仅课程负责人可修改排课/)).toBeInTheDocument();
  expect(screen.getAllByLabelText("开始周")[0]).toBeDisabled();
  expect(screen.queryByRole("button", { name: "保存此时段" })).not.toBeInTheDocument();
  cleanup();
  client.clear();
  data = { ...data, schedules: [] };
  const emptyClient = setup();
  expect(await screen.findByText(/这门课程还没有上课时段/)).toBeInTheDocument();
  emptyClient.clear();
});
