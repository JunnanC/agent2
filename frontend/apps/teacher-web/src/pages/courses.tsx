import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { useState } from "react";
import { teachingApi, timetableApi, type Course } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, ConfirmDialog, Modal, PageHeader, Panel, RequestStateView, useToast } from "@edu/ui";
import { AcademicCalendarFields } from "@/components/academic-calendar-fields";
import { calendarValid, defaultCalendar, resolvedCalendar } from "@/lib/academic-calendar";
import { CourseInvitation } from "@/components/course-invitation";
import { CourseCardArt } from "@/components/course-card-art";
import { COURSE_STATUS_LABEL, apiErrorMessage } from "@/lib/format";
import { allPages } from "@/lib/all-pages";

export function Courses() {
  const toast = useToast();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [calendar, setCalendar] = useState(() => defaultCalendar());
  const [deleteTarget, setDeleteTarget] = useState<Course | null>(null);
  const [search, setSearch] = useState("");
  const [selectedYear, setSelectedYear] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [scheduled, setScheduled] = useState(true);
  const [slots, setSlots] = useState([{ weekday: 1, start_period: 1, end_period: 2, week_start: 1, week_end: 16, classroom: "" }]);
  const [visibility, setVisibility] = useState<"PUBLIC" | "UNLISTED">("UNLISTED");

  const courses = useQuery({
    queryKey: keys.teachingCourses({ scope: "management" }),
    queryFn: () => allPages((page) => teachingApi.courses({ page, page_size: 100 })),
  });
  const timetable = useQuery({
    queryKey: keys.teachingTimetable(), queryFn: () => timetableApi.teaching(),
    enabled: Boolean(courses.data?.length),
  });
  const terms = new Map(timetable.data?.terms?.map((term) => [term.public_id, term]));
  const rows = (courses.data ?? []).map((course) => {
    const term = terms.get(course.term_id ?? "");
    const name = term?.name ?? course.term_name ?? "";
    const namedYear = name.match(/^(\d{4})\s*[-–—]\s*\d{4}/);
    const startsOn = term?.calendar?.starts_on ?? course.teaching_start ?? "";
    const date = startsOn.match(/^(\d{4})-(\d{2})/);
    // The school year starts in August, as in the student learning history.
    let year = 0;
    if (namedYear) year = Number(namedYear[1]);
    else if (date) year = Number(date[1]) - (Number(date[2]) < 8 ? 1 : 0);
    const label = name === "Legacy Current Term" ? "当前学期" : name.replace(/^\d{4}\s*[-–—]\s*\d{4}\s*学年\s*/, "") || "学期未标注";
    return { course, year, label, startsOn };
  });
  const yearsByTerm = new Map<string, number>();
  for (const { course, year } of rows) {
    if (!course.term_id || !year) continue;
    const previous = yearsByTerm.get(course.term_id);
    yearsByTerm.set(course.term_id, previous === undefined || previous === year ? year : 0);
  }
  for (const row of rows) {
    if (!row.year && row.course.term_id) row.year = yearsByTerm.get(row.course.term_id) ?? 0;
  }
  const years = [...new Set(rows.map(({ year }) => year))].sort((a, b) => b - a);
  const currentYear = rows.find(({ course, year }) => year > 0 && course.term_id === timetable.data?.term.public_id)?.year;
  const activeYear = selectedYear === "" ? (currentYear ?? years[0]) : Number(selectedYear);
  const semesters = new Map<string, typeof rows>();
  const query = search.trim().toLowerCase();
  for (const row of rows) {
    const { course, year, label } = row;
    if (year !== activeYear || !course.title.toLowerCase().includes(query)) continue;
    const key = course.term_id ?? label;
    const group = semesters.get(key);
    if (group) group.push(row);
    else semesters.set(key, [row]);
  }
  const semesterRows = [...semesters.values()].sort(([left], [right]) =>
    (left?.startsOn ?? "").localeCompare(right?.startsOn ?? ""));

  function openCreate() {
    setCalendar(defaultCalendar(timetable.data?.term));
    setCreateOpen(true);
  }

  const create = useMutation({
    mutationFn: () => teachingApi.createCourse({ title: title.trim(), summary: summary.trim(), visibility, enrollment_mode: "APPROVAL", academic_term: resolvedCalendar(calendar, Math.max(...slots.map((slot) => slot.week_end))), schedules: scheduled ? slots : [] }),
    onSuccess: (course) => {
      toast.notify(`课程「${course.title}」已创建`);
      setCreateOpen(false);
      setTitle(""); setSummary("");
      void client.invalidateQueries({ queryKey: keys.teachingCourses() });
      void client.invalidateQueries({ queryKey: keys.teachingTimetable() });
      navigate(`/courses/${course.public_id}`);
    },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const remove = useMutation({
    mutationFn: (course: Course) => teachingApi.deleteCourse(course.public_id, course.row_version),
    onSuccess: () => {
      toast.notify("课程已删除"); setDeleteTarget(null);
      void client.invalidateQueries({ queryKey: keys.teachingCourses() });
      void client.invalidateQueries({ queryKey: keys.teachingTimetable() });
    },
    onError: (error) => { toast.notify(apiErrorMessage(error), "error"); void courses.refetch(); },
  });
  const validSchedule = !scheduled || slots.length > 0 && slots.every((slot) => slot.start_period >= 1 && slot.end_period >= slot.start_period && slot.end_period <= 24 &&
    slot.week_start >= 1 && slot.week_end >= slot.week_start && slot.week_end <= 60);

  return (
    <>
      <PageHeader title="我的课程" actions={<Button variant="primary" onClick={openCreate}>新建课程</Button>} />
      <Panel className="courses-browser">
        <RequestStateView
          loading={courses.isLoading}
          error={courses.error}
          onRetry={() => void courses.refetch()}
          empty={!courses.data?.length}
          emptyState={(
            <div className="state-block">
              <strong>还没有课程</strong>
              <p>创建课程后，可邀请学生并配置实验。</p>
              <Button variant="primary" onClick={openCreate}>新建课程</Button>
            </div>
          )}
        >
          <div className="page-actions course-year-filters">
            <label>学年<select className="field" value={activeYear ?? ""} onChange={(event) => setSelectedYear(event.target.value)}>
              {years.map((year) => <option key={year} value={year}>{year ? `${year}–${year + 1} 学年` : "学年未标注"}</option>)}
            </select></label>
            <input className="field" aria-label="搜索课程" placeholder="搜索课程" value={search} onChange={(event) => setSearch(event.target.value)} />
          </div>
          {semesterRows.length === 0 && <p className="subtle">该学年没有匹配的课程。</p>}
          {semesterRows.map((semester) => <section className="course-year-semester" key={semester[0]?.course.term_id ?? semester[0]?.label}>
            <h2>{semester[0]?.label} <span className="subtle">{semester.length} 个教学班</span></h2>
            <div className="teacher-courses">{semester.map(({ course }) => <article className="teacher-course" key={course.public_id}>
              <CourseCardArt courseId={course.public_id} />
              <small>{COURSE_STATUS_LABEL[course.status] ?? course.status}</small>
              <h3>{course.title}</h3>
              <p>{course.active_enrollment_count} 名学生</p>
              <CourseInvitation courseId={course.public_id} courseStatus={course.status} />
              <footer className="teacher-course-footer">
                <Link to={`/courses/${course.public_id}/analytics`}>教学分析</Link>
                <div className="teacher-course-actions" role="group" aria-label={`${course.title}的课程操作`}>
                  <Button size="sm" onClick={() => setDeleteTarget(course)}>删除课程</Button>
                  <Link className="btn primary" to={`/courses/${course.public_id}`}>进入课程</Link>
                </div>
              </footer>
            </article>)}</div>
          </section>)}
        </RequestStateView>
      </Panel>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} eyebrow="课程"
        title="新建课程"
        actions={(
          <>
            <Button onClick={() => setCreateOpen(false)}>取消</Button>
            <Button variant="primary" disabled={!title.trim() || !validSchedule || !calendarValid(resolvedCalendar(calendar, Math.max(...slots.map((slot) => slot.week_end)))) || create.isPending} onClick={() => create.mutate()}>
              {create.isPending ? "创建中…" : "创建课程"}
            </Button>
          </>
        )}>
        <label className="form-label" htmlFor="c-title">课程名称 <span>必填</span></label>
        <input id="c-title" className="field" value={title} onChange={(event) => setTitle(event.target.value)} />
        <label className="form-label" htmlFor="c-summary">课程简介 <span>选填</span></label>
        <textarea id="c-summary" className="field" rows={3} value={summary} onChange={(event) => setSummary(event.target.value)} />
        <AcademicCalendarFields value={calendar} onChange={setCalendar} weekEnd={Math.max(...slots.map((slot) => slot.week_end))} disabled={create.isPending} />
        <label className="form-label"><input type="checkbox" checked={scheduled} onChange={event => setScheduled(event.target.checked)} /> 设置上课时间</label>
        {scheduled && <div className="course-schedule-editor-list">
          {slots.map((slot, index) => <fieldset className="lab-fields course-schedule-editor" key={index}>
            <legend>上课时间段 {index + 1}</legend>
            <label>星期<select className="field" value={slot.weekday} onChange={e => setSlots(slots.map((item, i) => i === index ? { ...item, weekday: Number(e.target.value) } : item))}>{["一", "二", "三", "四", "五", "六", "日"].map((day, dayIndex) => <option value={dayIndex + 1} key={day}>星期{day}</option>)}</select></label>
            {([["start_period", "开始节次"], ["end_period", "结束节次"], ["week_start", "开始周"], ["week_end", "结束周"]] as const).map(([key, label]) => <label key={key}>{label}<input className="field" type="number" min={1} max={key.includes("period") ? 24 : 60} value={slot[key]} onChange={e => setSlots(slots.map((item, i) => i === index ? { ...item, [key]: Number(e.target.value) } : item))} /></label>)}
            <label>教室<input className="field" value={slot.classroom} onChange={e => setSlots(slots.map((item, i) => i === index ? { ...item, classroom: e.target.value } : item))} /></label>
            {slots.length > 1 && <Button type="button" onClick={() => setSlots(slots.filter((_, i) => i !== index))}>删除此时段</Button>}
          </fieldset>)}
          <Button type="button" onClick={() => setSlots([...slots, { weekday: 1, start_period: 1, end_period: 2, week_start: 1, week_end: 16, classroom: "" }])}>添加上课时间段</Button>
        </div>}
        <label className="form-label" htmlFor="c-visibility">课程可见性</label>
        <select id="c-visibility" className="field" value={visibility} onChange={(event) => setVisibility(event.target.value as typeof visibility)}>
          <option value="UNLISTED">不公开展示</option><option value="PUBLIC">公开展示</option>
        </select>
        <p className="subtle">教师邀请直接加入；学生使用邀请码申请，需教师审核。</p>
      </Modal>
      <ConfirmDialog open={Boolean(deleteTarget)} onClose={() => setDeleteTarget(null)}
        onConfirm={() => { if (deleteTarget) remove.mutate(deleteTarget); }} busy={remove.isPending}
        title="删除课程？" confirmLabel="删除课程" tone="danger"
        description={<p>将从课程列表和课表移除「{deleteTarget?.title}」。历史作答、报告和审计记录保留。</p>} />
    </>
  );
}
