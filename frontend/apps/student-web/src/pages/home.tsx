import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { studentApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, RequestStateView, StatusBadge } from "@edu/ui";
import type { CalendarItem } from "@edu/ui";
import { isTaskActionable, studentTaskHref, studentTaskStatus, taskStatusTone, formatDate } from "@/lib/task-format";
import { StudentJournal } from "@/components/student-journal";
import { ExperimentReviewDialog } from "@/components/experiment-review-dialog";
import { StudentAgent } from "@/components/course-agent";
import { listStudentTasks } from "@/lib/student-tasks";
import { useStudentTimetable } from "@/lib/use-student-timetable";

const UNFINISHED_STATUSES = new Set(["ASSIGNED", "PROVISIONING", "READY", "IN_PROGRESS", "REPORT_DRAFT", "REJECTED", "FAILED"]);
const FOCUSED_TASKS_PAGE_SIZE = 3;
const MAX_TIMEOUT = 2_147_483_647;

export function Home() {
  const navigate = useNavigate();
  const schedule = useStudentTimetable();
  const [showExperiments, setShowExperiments] = useState(false);
  const [agendaNow, setAgendaNow] = useState(() => Date.now());
  const currentTime = Math.max(agendaNow, Date.now());
  const [selection, setSelection] = useState<{ term?: string; date: string | null; page: number }>({ term: schedule.term, date: null, page: 1 });
  const currentSelection = selection.term === schedule.term ? selection : { term: schedule.term, date: null, page: 1 };
  if (currentSelection !== selection) setSelection(currentSelection);

  const tasksQuery = useQuery({ queryKey: keys.tasks({ scope: "my" }), queryFn: () => listStudentTasks() });
  const enrollmentsQuery = useQuery({ queryKey: keys.enrollments({ status: "ACTIVE" }), queryFn: () => studentApi.myEnrollments({ status: "ACTIVE", page_size: 100 }) });

  const tasks = useMemo(() => tasksQuery.data?.rows ?? [], [tasksQuery.data]);
  useEffect(() => {
    const now = Date.now();
    const nextDeadline = tasks
      .map((task) => Date.parse(task.effective_deadline || task.window_end || ""))
      .filter((deadline) => Number.isFinite(deadline) && deadline > currentTime)
      .reduce((next, deadline) => Math.min(next, deadline), Number.POSITIVE_INFINITY);
    if (!Number.isFinite(nextDeadline)) return;
    const timer = window.setTimeout(() => setAgendaNow(Date.now()), Math.min(MAX_TIMEOUT, Math.max(1, nextDeadline - now)));
    return () => window.clearTimeout(timer);
  }, [tasks, currentTime]);
  useEffect(() => {
    const refreshClock = () => setAgendaNow(Date.now());
    const onVisibilityChange = () => {
      if (document.visibilityState === "visible") refreshClock();
    };
    window.addEventListener("focus", refreshClock);
    document.addEventListener("visibilitychange", onVisibilityChange);
    return () => {
      window.removeEventListener("focus", refreshClock);
      document.removeEventListener("visibilitychange", onVisibilityChange);
    };
  }, []);
  const courseNames = useMemo(() => new Map((enrollmentsQuery.data?.rows ?? []).map((enrollment) => [
    enrollment.course_id,
    enrollment.course_title || "课程",
  ])), [enrollmentsQuery.data]);
  const calendarItems = useMemo<(CalendarItem & { taskId: string })[]>(() => {
    const rows: (CalendarItem & { taskId: string })[] = [];
    const classes = schedule.timetable.data?.classes;
    if (!classes) return rows;
    const classesById = new Map(classes.map(course => [course.course_id, course]));
    for (const task of tasks) {
      const course = classesById.get(task.course_id);
      if (!course) continue;
      const deadline = task.effective_deadline || task.window_end;
      const deadlineAt = Date.parse(deadline || "");
      if (!isTaskActionable(task) || ["EXPIRED"].includes(task.status) || !deadline || !Number.isFinite(deadlineAt) || deadlineAt <= currentTime) continue;
      const dateKey = (value: string) => {
        const parsed = new Date(value.length === 10 ? `${value}T12:00:00` : value);
        return Number.isNaN(parsed.getTime()) ? "" : `${parsed.getFullYear()}-${String(parsed.getMonth() + 1).padStart(2, "0")}-${String(parsed.getDate()).padStart(2, "0")}`;
      };
      const start = dateKey(task.window_start || deadline);
      const end = dateKey(deadline);
      if (!start || !end) continue;
      const cursor = new Date(`${start}T12:00:00`);
      const last = new Date(`${end}T12:00:00`);
      for (let guard = 0; cursor <= last && guard < 366; guard += 1) {
        const date = `${cursor.getFullYear()}-${String(cursor.getMonth() + 1).padStart(2, "0")}-${String(cursor.getDate()).padStart(2, "0")}`;
        rows.push({
          taskId: task.public_id,
          date,
          title: task.title,
          context: courseNames.get(task.course_id) || course.course_title || "课程",
          subtitle: `完成度 ${task.progress}% · 截止 ${formatDate(deadline)}`,
          statusLabel: studentTaskStatus(task),
          statusTone: taskStatusTone(task.status),
          done: !UNFINISHED_STATUSES.has(task.status),
          onClick: () => navigate(studentTaskHref(task)),
        });
        cursor.setDate(cursor.getDate() + 1);
      }
    }
    return rows;
  }, [tasks, courseNames, navigate, schedule.timetable.data, currentTime]);

  const todayKey = useMemo(() => {
    const now = new Date(currentTime);
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  }, [currentTime]);

  const focusDate = useMemo(() => {
    const dates = [...new Set(calendarItems.filter((item) => !item.done).map((item) => item.date))].sort();
    return dates.find((date) => date >= todayKey) ?? dates[0] ?? null;
  }, [calendarItems, todayKey]);

  const selectedDate = currentSelection.date ?? focusDate ?? todayKey;
  const selectDate = (date: string) => setSelection({ term: schedule.term, date, page: 1 });
  const focusedItems = calendarItems.filter((item) => item.date === selectedDate);
  const taskPageCount = Math.max(1, Math.ceil(focusedItems.length / FOCUSED_TASKS_PAGE_SIZE));
  const taskPage = Math.min(currentSelection.page, taskPageCount);
  if (currentSelection === selection && taskPage !== selection.page && tasksQuery.isSuccess && schedule.timetable.isSuccess) {
    setSelection({ ...selection, page: taskPage });
  }
  const selectPage = (page: number) => setSelection({ ...currentSelection, date: selectedDate, page });
  const visibleItems = focusedItems.slice((taskPage - 1) * FOCUSED_TASKS_PAGE_SIZE, taskPage * FOCUSED_TASKS_PAGE_SIZE);


  return (
    <>
      <StudentJournal schedule={schedule} date={selectedDate} items={calendarItems} onSelect={selectDate}
        onOpenExperiments={() => setShowExperiments(true)}>
        <RequestStateView loading={tasksQuery.isLoading || schedule.timetable.isPending} error={tasksQuery.error || schedule.timetable.error}
          onRetry={() => { void tasksQuery.refetch(); void schedule.timetable.refetch(); }}
          empty={!focusedItems.length}
          emptyState={<p className="agenda-empty">{calendarItems.length ? "当天没有待办" : "暂无待办任务"}</p>}>
          <div className="calendar-focus-list" aria-live="polite">
            <div className="eyebrow">{formatDate(selectedDate)} · {focusedItems.length} 项待办</div>
            {visibleItems.map((item) => (
              <button key={item.taskId} type="button" className="calendar-focus-task" onClick={item.onClick}>
                <span><small className="calendar-focus-course">{item.context}</small><strong>{item.title}</strong><small>{item.subtitle}</small></span>
                <StatusBadge tone={item.statusTone ?? "neutral"}>{item.statusLabel}</StatusBadge>
              </button>
            ))}
            {taskPageCount > 1 && (
              <nav aria-label="待完成任务分页" style={{ display: "flex", alignItems: "center", justifyContent: "flex-end", flexWrap: "wrap", gap: 8 }}>
                <Button size="sm" disabled={taskPage === 1}
                  onClick={() => selectPage(taskPage - 1)}>上一页</Button>
                <span className="subtle">第 {taskPage} / {taskPageCount} 页</span>
                <Button size="sm" disabled={taskPage === taskPageCount}
                  onClick={() => selectPage(taskPage + 1)}>下一页</Button>
              </nav>
            )}
          </div>
        </RequestStateView>
      </StudentJournal>
      {showExperiments && <ExperimentReviewDialog tasks={tasks} loading={tasksQuery.isLoading}
        error={tasksQuery.error} onRetry={() => void tasksQuery.refetch()} onClose={() => setShowExperiments(false)} />}
      <StudentAgent />
    </>
  );
}
