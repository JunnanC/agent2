import { ChapterResources } from "@/components/chapter-resources";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useLocation, useNavigate, useParams } from "react-router-dom";
import { studentApi, timetableApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { EmptyState, Markdown, Modal, Panel, RequestStateView, StatusBadge, ScheduleSlots } from "@edu/ui";
import { formatDate, formatDateTime, studentTaskAccess, studentTaskHref, studentTaskStatus, taskStatusTone } from "@/lib/task-format";
import { CourseDiscussion } from "@/components/course-discussion";
import { CourseAgent } from "@/components/course-agent";
import { EnrollmentExit } from "@/components/enrollment-exit";
import { ApiError } from "@edu/auth-client";
import { listStudentTasks } from "@/lib/student-tasks";

function hasIndependentScroll(content: HTMLElement) {
  return ["auto", "scroll"].includes(window.getComputedStyle(content).overflowY);
}

export function CourseDetail({ discussionPage = false }: { discussionPage?: boolean }) {
  const { courseId = "", chapterId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();
  const [openedUpdate, setOpenedUpdate] = useState<{ courseId: string; title: string; body: string; time: string } | null>(null);
  const contentRef = useRef<HTMLElement>(null);
  const chapterListRef = useRef<HTMLDivElement>(null);
  const lastOpenedChapter = useRef<string | null>(null);
  const detail = useQuery({ queryKey: keys.course(courseId), queryFn: () => studentApi.courseDetail(courseId),
    staleTime: 0, refetchOnMount: "always", retry: false });
  const canRead = detail.isSuccess && !detail.isFetching;
  const loadOverview = canRead && !discussionPage && !chapterId;
  const enrollments = useQuery({ queryKey: keys.enrollments({ status: "ACTIVE" }),
    queryFn: () => studentApi.myEnrollments({ page_size: 100, status: "ACTIVE" }), enabled: loadOverview });
  const enrollment = enrollments.data?.rows.find((row) => row.course_id === courseId && row.status === "ACTIVE");
  const chapters = useQuery({ queryKey: keys.courseResource(courseId, "chapters"), queryFn: () => studentApi.courseChapters(courseId),
    enabled: canRead });
  const announcements = useQuery({ queryKey: keys.courseResource(courseId, "announcements"), queryFn: () => studentApi.courseAnnouncements(courseId), enabled: loadOverview });
  const events = useQuery({ queryKey: keys.courseResource(courseId, "calendar-events"), queryFn: () => studentApi.courseCalendarEvents(courseId), enabled: loadOverview });
  const termId = detail.data?.term_id;
  const timetable = useQuery({ queryKey: keys.timetable(termId), queryFn: () => timetableApi.retrieve({ term_id: termId }),
    enabled: loadOverview && Boolean(termId) });
  const tasks = useQuery({ queryKey: keys.tasks({ course_id: courseId }), queryFn: () => listStudentTasks({ course_id: courseId }), enabled: loadOverview });
  const chapterRows = chapters.data?.rows ?? [];
  const selectedChapter = chapterRows.find(chapter => chapter.public_id === chapterId);
  const calendarEntries = [
    ...(events.data?.rows ?? []).map(event => ({ id: `event-${event.public_id}`, title: event.title,
      date: event.start_at, end: event.end_at, body: event.description || "暂无详细说明。", href: "", kind: event.kind || "日历事件" })),
    ...(tasks.data?.rows ?? []).map(task => ({ id: `task-${task.public_id}`, title: task.title,
      date: task.window_start || task.effective_deadline || task.window_end, end: task.effective_deadline || task.window_end,
      body: "", href: studentTaskHref(task), kind: "实验任务" })),
  ].sort((a, b) => (a.date || "9999").localeCompare(b.date || "9999"));

  useLayoutEffect(() => {
    if (!chapterId || discussionPage) {
      lastOpenedChapter.current = null;
      return;
    }
    const content = contentRef.current;
    if (!canRead || !chapters.isSuccess || !content || lastOpenedChapter.current === location.pathname) return;
    lastOpenedChapter.current = location.pathname;
    if (location.hash) return;

    if (hasIndependentScroll(content)) {
      content.scrollTop = 0;
    } else {
      content.scrollIntoView({ behavior: "instant", block: "start" });
    }
  }, [canRead, chapterId, chapters.isSuccess, discussionPage, location.hash, location.pathname]);

  useEffect(() => {
    if (!canRead || discussionPage || !location.hash) return;
    const id = decodeURIComponent(location.hash.slice(1));
    const frame = window.requestAnimationFrame(() => {
      document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [canRead, discussionPage, chapters.isSuccess, location.hash]);

  useEffect(() => {
    const list = chapterListRef.current;
    const active = list?.querySelector<HTMLElement>('.course-chapter-row[aria-current]');
    if (!list || !active || list.scrollHeight <= list.clientHeight) return;
    const bounds = list.getBoundingClientRect();
    const row = active.getBoundingClientRect();
    if (row.top < bounds.top) list.scrollTop += row.top - bounds.top;
    else if (row.bottom > bounds.bottom) list.scrollTop += row.bottom - bounds.bottom;
  }, [canRead, chapters.isSuccess, chapterId, discussionPage]);

  const scrollToChapter = (chapterId: string) => {
    navigate(`/courses/${courseId}/chapters/${encodeURIComponent(chapterId)}`);
  };

  if (detail.error instanceof ApiError && ["ACTIVE_ENROLLMENT_REQUIRED", "RESOURCE_NOT_FOUND"].includes(detail.error.payload?.code ?? "")) {
    return <EmptyState title="暂时无法进入课程" hint="需要教师通过选课申请后才能查看课程内容。"
      action={<Link className="btn primary" to="/courses">返回我的课程</Link>} />;
  }
  if (detail.isPending || detail.isFetching || detail.error || !detail.data) {
    return <RequestStateView loading={detail.isPending || detail.isFetching} error={detail.error} empty={!detail.data}
      onRetry={() => void detail.refetch()} emptyState={<EmptyState title="无法进入课程" hint="请先等待教师审核通过，课程才会加入我的课程。" />} />;
  }

  const backToCourse = <Link className="btn sm" to={`/courses/${courseId}`}>返回课程介绍</Link>;

  return (
    <>
      <header className="course-overview-heading">
        <h1>{discussionPage ? `${detail.data.title} · 课程问答` : detail.data.title}</h1>
        {!chapterId && !discussionPage && <Link to="/courses">我的课程</Link>}
      </header>
      <div className="course-learning-shell">
        <aside className="panel course-chapter-nav">
          <nav className="student-course-nav" aria-label="教学班模块">
            {[
              ["course-info", "课程介绍"], ["course-tasks", "实验任务"],
              ...(termId ? [["course-schedule", "班级课表"]] : []),
              ["course-updates", "公告与日历"],
            ].map(([id, label]) => <Link key={id} to={`/courses/${courseId}#${id}`}
              aria-current={!chapterId && !discussionPage && (location.hash || "#course-info") === `#${id}` ? "location" : undefined}>
              {label}
            </Link>)}
          </nav>
          <div className="panel-title">
            <h2 style={{ fontSize: 15 }}>课程章节</h2>
            <StatusBadge tone="good">已加入</StatusBadge>
          </div>
          <div ref={chapterListRef} className="course-chapter-list">
            <RequestStateView loading={chapters.isLoading} error={chapters.error}
              onRetry={() => void chapters.refetch()}
              empty={!chapters.data?.rows.length}
              emptyState={<div className="state-block"><strong>暂无章节</strong><p>教师尚未发布课程章节。</p></div>}>
              <div>
                {chapterRows.map((chapter, index) => (
                  <button type="button" key={chapter.public_id}
                    className={`course-chapter-row${chapter.public_id === chapterId ? " active" : ""}`}
                    aria-current={chapter.public_id === chapterId ? "location" : undefined}
                    onClick={() => scrollToChapter(chapter.public_id)}>
                    <span>{index + 1}</span>
                    <strong>{chapter.title}</strong>
                    {chapter.description ? <small>章节说明</small> : null}
                  </button>
                ))}
              </div>
            </RequestStateView>
            <Link to={`/courses/${courseId}/questions`}
              className={`course-chapter-row${discussionPage ? " active" : ""}`}
              aria-current={discussionPage ? "page" : undefined}>
              <span>{chapterRows.length + 1}</span><strong>课程问答</strong>
            </Link>
          </div>
        </aside>

        <section ref={contentRef} className="course-learning-main" aria-label="课程内容">
          {discussionPage || (chapterId && !selectedChapter) ? backToCourse : null}
          {chapterId ? <>
            <RequestStateView loading={chapters.isLoading} error={chapters.error} onRetry={() => void chapters.refetch()}
              empty={!selectedChapter} emptyState={<EmptyState title="章节不存在或尚未发布" />}>
              {selectedChapter && <Panel title={<h2>{selectedChapter.title}</h2>} actions={backToCourse}>
                <p className="course-chapter-description">{selectedChapter.description || "本章节暂未提供说明。"}</p>
                {selectedChapter.content && <Markdown source={selectedChapter.content} />}
              </Panel>}
            </RequestStateView>
            {selectedChapter && <ChapterResources key={chapterId} courseId={courseId} chapterId={chapterId} />}
          </> : discussionPage ? <CourseDiscussion key={courseId} courseId={courseId} /> : <>
          <Panel id="course-info" title={<h2>课程介绍</h2>} actions={enrollment ? <EnrollmentExit enrollment={enrollment} onExited={() => navigate("/courses", { replace: true })} /> : undefined}>
            {detail.data.summary && <p className="course-chapter-description">{detail.data.summary}</p>}
            <dl className="course-overview-facts">
              <div><dt>任课教师</dt><dd>{detail.data.owner_name || "—"}</dd></div>
              <div><dt>课程代码</dt><dd>{detail.data.timetable_code || detail.data.code || "—"}</dd></div>
              {detail.data.term_name && <div><dt>学期</dt><dd>{detail.data.term_name === "Legacy Current Term" ? "当前学期" : detail.data.term_name}</dd></div>}
              {detail.data.teaching_end && <div><dt>课程截止</dt><dd>{formatDate(detail.data.teaching_end)}</dd></div>}
            </dl>
            {detail.data.description && detail.data.description !== detail.data.summary &&
              <details className="course-overview-description"><summary>完整课程说明</summary><Markdown source={detail.data.description} /></details>}
          </Panel>

          <Panel id="course-tasks" title={<><h2>本课程实验任务</h2><span className="subtle">按截止时间处理</span></>}>
            <RequestStateView loading={tasks.isLoading} error={tasks.error}
              onRetry={() => void tasks.refetch()}
              empty={!tasks.data?.rows.length}
              emptyState={<EmptyState title="本课程暂无实验任务" hint="实验发布后会出现在这里。" />}>
              <div>
                {(tasks.data?.rows ?? []).map((task) => {
                  const action = studentTaskAccess(task);
                  return <div className="task-row" key={task.public_id}>
                    <div>
                      <Link className="task-title" to={action.href}>{task.title}</Link>
                      <div className="task-meta">完成度 {task.progress}% · 截止 {formatDateTime(task.effective_deadline)}</div>
                    </div>
                    <div className="task-side">
                      <StatusBadge tone={taskStatusTone(task.status)}>{studentTaskStatus(task)}</StatusBadge>
                      <Link className="btn sm" to={action.href}>{action.label}</Link>
                    </div>
                  </div>;
                })}
              </div>
            </RequestStateView>
          </Panel>

          {termId && <Panel id="course-schedule" title={<h2>班级课表</h2>}>
            <RequestStateView loading={timetable.isLoading} error={timetable.error} onRetry={() => void timetable.refetch()} empty={false}>
              <ScheduleSlots slots={timetable.data?.schedules.filter((slot) => slot.course_id === courseId) ?? []} />
            </RequestStateView>
          </Panel>}

          <div id="course-updates" className="grid equal">
            <Panel title={<h2>课程公告</h2>}>
              <RequestStateView loading={announcements.isLoading} error={announcements.error}
                onRetry={() => void announcements.refetch()}
                empty={!announcements.data?.rows.length}
                emptyState={<EmptyState title="暂无公告" />}>
                <div>
                  {(announcements.data?.rows ?? []).map((announcement) => (
                    <button type="button" className="item course-update-entry" key={announcement.public_id}
                      onClick={() => setOpenedUpdate({ courseId, title: announcement.title, body: announcement.body || "暂无公告正文。", time: formatDateTime(announcement.published_at) })}>
                      <span><strong>{announcement.title}</strong><small>{formatDateTime(announcement.published_at)}</small></span>
                      <span className="subtle">查看公告</span>
                    </button>
                  ))}
                </div>
              </RequestStateView>
            </Panel>

            <Panel title={<h2>课程日历</h2>}>
              <RequestStateView loading={events.isLoading || tasks.isLoading} error={events.error || tasks.error}
                onRetry={() => { void events.refetch(); void tasks.refetch(); }}
                empty={!calendarEntries.length}
                emptyState={<EmptyState title="暂无日历事件" />}>
                <div>
                  {calendarEntries.map(event => {
                    const content = <><span><strong>{event.title}</strong><small>{formatDateTime(event.date)}</small></span>
                      <span className="status blue">{event.kind}</span></>;
                    return event.href ? <Link className="item course-update-entry" key={event.id} to={event.href}>{content}</Link>
                      : <button type="button" className="item course-update-entry" key={event.id}
                        onClick={() => setOpenedUpdate({ courseId, title: event.title, body: event.body,
                          time: `${formatDateTime(event.date)}${event.end ? ` — ${formatDateTime(event.end)}` : ""}` })}>{content}</button>;
                  })}
                </div>
              </RequestStateView>
            </Panel>
          </div>
          <div id="course-agent"><CourseAgent key={courseId} courseId={courseId} /></div>
          </>}
        </section>
      </div>
      <Modal open={openedUpdate?.courseId === courseId && !chapterId && !discussionPage} onClose={() => setOpenedUpdate(null)} title={openedUpdate?.title || "课程动态"}
        actions={<button type="button" className="btn" onClick={() => setOpenedUpdate(null)}>关闭</button>}>
        <p className="subtle">{openedUpdate?.time}</p>
        <Markdown source={openedUpdate?.body || ""} />
      </Modal>
    </>
  );
}
