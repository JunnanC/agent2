import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { timetableApi, type CourseScheduleWeeks, type CourseTimetableData, type EditableCourseSchedule } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, RequestStateView, useToast } from "@edu/ui";
import { ApiError } from "@edu/auth-client";
import { apiErrorMessage } from "@/lib/format";

const weekdays = ["", "周一", "周二", "周三", "周四", "周五", "周六", "周日"];
const parityLabels = { ALL: "每周", ODD: "单周", EVEN: "双周" };

function scheduleError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 412) return "排课已被修改，请重新读取后再保存。";
    const detail = error.payload?.detail as { schedule?: string; course?: string } | undefined;
    if (typeof detail?.schedule === "string") return detail.schedule;
    if (typeof detail?.course === "string") return detail.course;
  }
  return apiErrorMessage(error);
}

function ScheduleWeeksRow({ courseId, schedule, canEdit, termWeeks, reload }: {
  courseId: string; schedule: EditableCourseSchedule; canEdit: boolean; termWeeks?: number; reload: () => void;
}) {
  const id = useId();
  const client = useQueryClient();
  const toast = useToast();
  const [weeks, setWeeks] = useState<CourseScheduleWeeks>({ week_start: schedule.week_start ?? 1,
    week_end: schedule.week_end ?? termWeeks ?? 16, week_parity: schedule.week_parity });
  const validRange = Number.isInteger(weeks.week_start) && Number.isInteger(weeks.week_end) &&
    weeks.week_start >= 1 && weeks.week_end >= weeks.week_start && weeks.week_end <= 60;
  const validParity = weeks.week_parity === "ALL" || weeks.week_start !== weeks.week_end ||
    (weeks.week_start % 2 === 1) === (weeks.week_parity === "ODD");
  const changed = weeks.week_start !== schedule.week_start || weeks.week_end !== schedule.week_end || weeks.week_parity !== schedule.week_parity;
  const save = useMutation({
    mutationFn: () => timetableApi.setCourseScheduleWeeks(courseId, schedule.public_id, weeks, schedule.row_version),
    onSuccess: (saved) => {
      client.setQueryData<CourseTimetableData>(keys.teachingCourseTimetable(courseId), (old) => old && {
        ...old, schedules: old.schedules.map((slot) => slot.public_id === saved.public_id ? saved : slot),
      });
      void client.invalidateQueries({ queryKey: keys.teachingTimetable() });
      toast.notify("上课时间已保存，课表已同步更新");
    },
  });
  return <section className="course-schedule-row" aria-label={`${weekdays[schedule.weekday]}第${schedule.start_period}至${schedule.end_period}节`}>
    <div className="course-schedule-summary">
      <h3>{weekdays[schedule.weekday]} · 第 {schedule.start_period}–{schedule.end_period} 节</h3>
      <p className="small">{schedule.classroom || "教室待定"}{schedule.instructor_name && ` · ${schedule.instructor_name}`}</p>
      <p className="small">当前：{schedule.week_start == null ? "不限开始周" : `第 ${schedule.week_start} 周起`}，
        {schedule.week_end == null ? "不限结束周" : `第 ${schedule.week_end} 周止`} · {parityLabels[schedule.week_parity]}</p>
    </div>
    <form className="course-schedule-form" onSubmit={(event) => { event.preventDefault(); if (canEdit && validRange && validParity && changed) save.mutate(); }}>
      <fieldset aria-label="授课周次" disabled={!canEdit || save.isPending}>
        <label htmlFor={`${id}-start`}>开始周<input id={`${id}-start`} className="field" type="number" min={1} max={60} required
          value={weeks.week_start || ""} onChange={(event) => { setWeeks({ ...weeks, week_start: Number(event.target.value) }); save.reset(); }} /></label>
        <label htmlFor={`${id}-end`}>结束周<input id={`${id}-end`} className="field" type="number" min={weeks.week_start || 1} max={60} required
          value={weeks.week_end || ""} onChange={(event) => { setWeeks({ ...weeks, week_end: Number(event.target.value) }); save.reset(); }} /></label>
        <label htmlFor={`${id}-parity`}>授课周<select id={`${id}-parity`} className="field" value={weeks.week_parity}
          onChange={(event) => { setWeeks({ ...weeks, week_parity: event.target.value as CourseScheduleWeeks["week_parity"] }); save.reset(); }}>
          <option value="ALL">每周</option><option value="ODD">单周</option><option value="EVEN">双周</option>
        </select></label>
      </fieldset>
      {!validRange && <p role="alert">请填写 1–60 的整数周次，结束周不能早于开始周。</p>}
      {validRange && !validParity && <p role="alert">周次范围内没有符合单双周的教学周。</p>}
      {termWeeks != null && weeks.week_end > termWeeks && <p role="status" className="small">结束周超出学期日期范围，请先在教学日程中设置学期时间；课表只显示学期日期内的课程。</p>}
      {save.isError && <p role="alert">{scheduleError(save.error)} <button type="button" className="text-button" onClick={reload}>重新读取排课</button></p>}
      {canEdit && <div className="course-schedule-save"><span className="small">{changed ? "有未保存的修改" : "已保存"}</span>
        <Button type="submit" disabled={!changed || !validRange || !validParity || save.isPending}>{save.isPending ? "保存中…" : "保存此时段"}</Button></div>}
    </form>
  </section>;
}

export function CourseScheduleSettings({ courseId }: { courseId: string }) {
  const timetable = useQuery({ queryKey: keys.teachingCourseTimetable(courseId), queryFn: () => timetableApi.teachingCourse(courseId) });
  const calendar = timetable.data?.term.calendar;
  const monday = calendar ? new Date(`${calendar.starts_on}T00:00:00Z`) : undefined;
  if (monday) monday.setUTCDate(monday.getUTCDate() - (monday.getUTCDay() + 6) % 7);
  const termWeeks = calendar && monday ? Math.floor((Date.parse(`${calendar.ends_on}T00:00:00Z`) - +monday) / 604_800_000) + 1 : undefined;
  return <div className="course-schedule-settings">
    <p>分别设置每个上课时段的周次，保存后同步更新教师和学生课表。</p>
    {calendar ? <p className="small">学期：{calendar.starts_on} 至 {calendar.ends_on}，开始日期所在周为第 1 周。单双周按教学周计算。</p>
      : <p className="small">此学期尚未设置日期。请先在教学日程中设置学期时间，课表才能按教学周筛选。</p>}
    {timetable.data && !timetable.data.can_edit && <p className="small">仅课程负责人可修改排课；已关闭或归档的课程不可修改。</p>}
    <RequestStateView loading={timetable.isPending} error={timetable.error} onRetry={() => void timetable.refetch()}
      empty={!timetable.data?.schedules.length} emptyState={<p className="empty">这门课程还没有上课时段，可从教学日程导入课表。</p>}>
      {timetable.data?.schedules.map((schedule) => <ScheduleWeeksRow key={`${schedule.public_id}-${schedule.row_version}`} courseId={courseId}
        schedule={schedule} canEdit={timetable.data.can_edit} termWeeks={termWeeks} reload={() => void timetable.refetch()} />)}
    </RequestStateView>
  </div>;
}
