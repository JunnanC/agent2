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
  timetableApi: { teachingCourse: vi.fn(), setCourseScheduleWeeks: vi.fn(), addCourseSchedules: vi.fn(), deleteCourseSchedule: vi.fn() },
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
  vi.mocked(timetableApi.deleteCourseSchedule).mockImplementation(async (_, id) => {
    data = { ...data, schedules: data.schedules.filter(slot => slot.public_id !== id) };
  });
  vi.mocked(timetableApi.addCourseSchedules).mockImplementation(async (_, slots) => {
    const created = slots.map((slot, index) => ({ ...first, ...slot, public_id: `new-${index}`, row_version: 1 }));
    data = { ...data, schedules: [...data.schedules, ...created] };
    return created;
  });
  vi.mocked(timetableApi.setCourseScheduleWeeks).mockImplementation(async (_, id, weeks, version) => {
    const saved = { ...data.schedules.find(slot => slot.public_id === id)!, ...weeks, row_version: version + 1 };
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
    week_start: 2, week_end: 14, week_parity: "EVEN", classroom: "教1-302",
  }, 3));
  expect(await screen.findByText("上课时间已保存，课表已同步更新")).toBeInTheDocument();
  expect(thursday.getByLabelText("开始周")).toHaveValue(1);
  await waitFor(() => expect(client.getQueryState(keys.teachingTimetable("fall"))?.isInvalidated).toBe(true));
  expect(client.getQueryData<CourseTimetableData>(keys.teachingCourseTimetable("course"))?.schedules[0]).toMatchObject({
    week_start: 2, week_end: 14, week_parity: "EVEN", row_version: 4,
  });
  client.clear();
});

it("fills a pending classroom, changes it and clears it without changing the weeks", async () => {
  data = { ...data, schedules: [{ ...first, classroom: "" }, second] };
  const client = setup();
  const row = () => within(screen.getByRole("region", { name: "周一第1至2节" }));
  await screen.findByText(/教室待定/);
  expect(row().getByRole("button", { name: "保存此时段" })).toBeDisabled();
  for (const [value, expected, version] of [["  实验楼-205  ", "实验楼-205", 3], ["教1-303", "教1-303", 4], ["", "", 5]] as const) {
    fireEvent.change(row().getByLabelText("教室"), { target: { value } });
    fireEvent.click(row().getByRole("button", { name: "保存此时段" }));
    await waitFor(() => expect(timetableApi.setCourseScheduleWeeks).toHaveBeenLastCalledWith("course", "slot-mon", {
      week_start: 1, week_end: 16, week_parity: "ALL", classroom: expected,
    }, version));
    await waitFor(() => expect(row().getByRole("button", { name: "保存此时段" })).toBeDisabled());
    expect(row().getByText(new RegExp(`${expected || "教室待定"} · 王老师`))).toBeInTheDocument();
    expect(client.getQueryData<CourseTimetableData>(keys.teachingCourseTimetable("course"))?.schedules[0]?.classroom).toBe(expected);
  }
  expect(within(screen.getByRole("region", { name: "周四第3至4节" })).getByLabelText("教室")).toHaveValue(second.classroom);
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
  fireEvent.change(row.getByLabelText("教室"), { target: { value: "实验楼-205" } });
  fireEvent.click(row.getByRole("button", { name: "保存此时段" }));
  expect(await row.findByRole("alert")).toHaveTextContent("排课已被修改");
  expect(row.getByLabelText("开始周")).toHaveValue(4);
  expect(row.getByLabelText("结束周")).toHaveValue(15);
  expect(row.getByLabelText("授课周")).toHaveValue("ODD");
  expect(row.getByLabelText("教室")).toHaveValue("实验楼-205");
  client.clear();
});

it("shows read-only schedules and an honest empty state", async () => {
  data = { ...data, can_edit: false };
  const client = setup();
  expect(await screen.findByText(/仅课程负责人可修改排课/)).toBeInTheDocument();
  expect(screen.getAllByLabelText("开始周")[0]).toBeDisabled();
  expect(screen.getAllByLabelText("教室")[0]).toBeDisabled();
  expect(screen.queryByRole("button", { name: "保存此时段" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "删除此时段" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "添加上课时间段" })).not.toBeInTheDocument();
  cleanup();
  client.clear();
  data = { ...data, schedules: [] };
  const emptyClient = setup();
  expect(await screen.findByText(/这门课程还没有上课时段/)).toBeInTheDocument();
  emptyClient.clear();
});

it("opens the add form above the rows, cancels without posting and creates a slot", async () => {
  const client = setup();
  const addButton = await screen.findByRole("button", { name: "添加上课时间段" });
  fireEvent.click(addButton);
  let form = within(screen.getByRole("form", { name: "添加上课时间段" }));
  expect(form.getByLabelText("星期")).toHaveFocus();
  fireEvent.click(form.getByRole("button", { name: "取消添加" }));
  expect(timetableApi.addCourseSchedules).not.toHaveBeenCalled();
  expect(screen.queryByRole("form", { name: "添加上课时间段" })).not.toBeInTheDocument();
  fireEvent.click(addButton);
  form = within(screen.getByRole("form", { name: "添加上课时间段" }));
  fireEvent.change(form.getByLabelText("星期"), { target: { value: "2" } });
  fireEvent.change(form.getByLabelText("教室"), { target: { value: "教2-301" } });
  fireEvent.click(form.getByRole("button", { name: "确认添加" }));
  expect(await screen.findByText("上课时间段已添加，课表已同步更新")).toBeInTheDocument();
  expect(timetableApi.addCourseSchedules).toHaveBeenCalledWith("course", [{
    weekday: 2, start_period: 1, end_period: 2, week_start: 1, week_end: 16, week_parity: "ALL", classroom: "教2-301",
  }]);
  expect(screen.getByRole("region", { name: "周二第1至2节" })).toBeInTheDocument();
  expect(screen.queryByRole("form", { name: "添加上课时间段" })).not.toBeInTheDocument();
  expect(client.getQueryState(keys.teachingTimetable("fall"))?.isInvalidated).toBe(true);
  client.clear();
});

it("preserves the add form on conflicts and rejects fractional periods", async () => {
  vi.mocked(timetableApi.addCourseSchedules).mockRejectedValue(new ApiError({
    status: 409, url: "/timetable", method: "POST", kind: "conflict",
    payload: { code: "CONTENT_STATE_CONFLICT", message: "排课重复", detail: { schedule: "上课时间段与已有排课重复" } },
  }));
  const client = setup();
  fireEvent.click(await screen.findByRole("button", { name: "添加上课时间段" }));
  const form = within(screen.getByRole("form", { name: "添加上课时间段" }));
  fireEvent.change(form.getByLabelText("开始节次"), { target: { value: "1.5" } });
  expect(form.getByRole("button", { name: "确认添加" })).toBeDisabled();
  fireEvent.change(form.getByLabelText("开始节次"), { target: { value: "1" } });
  fireEvent.change(form.getByLabelText("教室"), { target: { value: "教1-302" } });
  fireEvent.click(form.getByRole("button", { name: "确认添加" }));
  expect(await form.findByRole("alert")).toHaveTextContent("上课时间段与已有排课重复");
  expect(form.getByLabelText("教室")).toHaveValue("教1-302");
  expect(screen.getAllByRole("region")).toHaveLength(2);
  client.clear();
});

it("confirms the exact duplicate slot and deletes only it with its version", async () => {
  const duplicate = { ...first, public_id: "duplicate", classroom: "", week_parity: "ODD" as const };
  data = { ...data, schedules: [first, duplicate, second] };
  const client = setup();
  const rows = await screen.findAllByRole("region", { name: "周一第1至2节" });
  fireEvent.click(within(rows[1]!).getByRole("button", { name: "删除此时段" }));
  let dialog = within(screen.getByRole("dialog", { name: "删除上课时间段" }));
  expect(dialog.getByText(/教室待定/)).toBeInTheDocument();
  expect(dialog.getByText(/单周/)).toBeInTheDocument();
  fireEvent.click(dialog.getByRole("button", { name: "取消" }));
  expect(timetableApi.deleteCourseSchedule).not.toHaveBeenCalled();
  fireEvent.click(within(rows[1]!).getByRole("button", { name: "删除此时段" }));
  dialog = within(screen.getByRole("dialog", { name: "删除上课时间段" }));
  fireEvent.click(dialog.getByRole("button", { name: "确认删除" }));
  expect(await screen.findByText("上课时间段已删除，课表已同步更新")).toBeInTheDocument();
  expect(timetableApi.deleteCourseSchedule).toHaveBeenCalledExactlyOnceWith("course", "duplicate", 3);
  expect(screen.getAllByRole("region", { name: "周一第1至2节" })).toHaveLength(1);
  expect(client.getQueryData<CourseTimetableData>(keys.teachingCourseTimetable("course"))?.schedules.map(slot => slot.public_id)).toEqual(["slot-mon", "slot-thu"]);
  expect(client.getQueryState(keys.teachingTimetable("fall"))?.isInvalidated).toBe(true);
  client.clear();
});

it("retains failed deletions and reloads an outdated schedule", async () => {
  vi.mocked(timetableApi.deleteCourseSchedule).mockRejectedValue(new ApiError({
    status: 412, url: "/timetable/slot-mon", method: "DELETE", kind: "conflict",
    payload: { code: "ROW_VERSION_CONFLICT", message: "排课已被修改" },
  }));
  const client = setup();
  const row = within(await screen.findByRole("region", { name: "周一第1至2节" }));
  fireEvent.change(row.getByLabelText("开始周"), { target: { value: "2" } });
  fireEvent.click(row.getByRole("button", { name: "删除此时段" }));
  const dialog = within(screen.getByRole("dialog", { name: "删除上课时间段" }));
  fireEvent.click(dialog.getByRole("button", { name: "确认删除" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent("排课已被修改");
  expect(row.getByLabelText("开始周")).toHaveValue(2);
  expect(client.getQueryData<CourseTimetableData>(keys.teachingCourseTimetable("course"))?.schedules).toHaveLength(2);
  data = { ...data, schedules: [{ ...first, row_version: 4 }, second] };
  fireEvent.click(dialog.getByRole("button", { name: "重新读取排课" }));
  await waitFor(() => expect(timetableApi.teachingCourse).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  client.clear();
});

it("blocks duplicate deletes while pending and allows adding after deleting the last slot", async () => {
  let finishDelete!: () => void;
  vi.mocked(timetableApi.deleteCourseSchedule).mockImplementation(() => new Promise<void>(resolve => {
    finishDelete = () => { data = { ...data, schedules: [] }; resolve(); };
  }));
  data = { ...data, schedules: [first] };
  const client = setup();
  fireEvent.click(within(await screen.findByRole("region")).getByRole("button", { name: "删除此时段" }));
  const dialog = within(screen.getByRole("dialog"));
  fireEvent.click(dialog.getByRole("button", { name: "确认删除" }));
  expect(await dialog.findByRole("button", { name: "处理中…" })).toBeDisabled();
  expect(dialog.getByRole("button", { name: "取消" })).toBeDisabled();
  expect(timetableApi.deleteCourseSchedule).toHaveBeenCalledTimes(1);
  finishDelete();
  expect(await screen.findByText(/这门课程还没有上课时段/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "添加上课时间段" })).toBeEnabled();
  client.clear();
});
