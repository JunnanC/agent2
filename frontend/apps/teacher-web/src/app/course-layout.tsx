import { useState, type ReactNode } from "react";
import { Link, useLocation, useParams, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { teachingApi } from "@edu/api-client";
import type { Announcement, Publication } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, Panel, RequestStateView, EmptyState, ToastProvider, useToast } from "@edu/ui";
import { CourseMaterials } from "@/components/course-materials";
import { CourseInvitationActions } from "@/components/course-invitation";
import { ClassExperiments, type ExperimentRow } from "@/components/class-experiments";
import { TeacherDialog, TeacherIcon } from "@/components/teacher-b";
import { Analytics } from "@/pages/analytics";
import { Enrollments } from "@/pages/enrollments";
import { Students } from "@/pages/students";
import { CourseAgentSettings } from "@/components/course-agent-settings";
import { CourseScheduleSettings } from "@/components/course-schedule-settings";
import { ExtensionRequests } from "@/components/extension-requests";
import { PublicationAudienceDialog } from "@/components/publication-audience-dialog";
import { Publishing } from "@/pages/publishing";
import { publicationStatus, usePublicationClock } from "@/lib/publication-status";
import { isReportPublication, reviewLink, schoolDateTime, useAgendaPublications, usePublicationReports } from "@/lib/teaching-agenda";

const courseActions = [
  { label: "学生名单", icon: "users" }, { label: "成绩分析", icon: "chart" },
  { label: "课程邀请码", icon: "copy" }, { label: "教学班管理", icon: "terminal" },
  { label: "开发助手", icon: "terminal" },
  { label: "延期申请", icon: "calendar" },
] as const;

const courseTools = [
  { label: "上课时间", icon: "calendar", hint: "调整开始周、结束周和单双周", View: CourseScheduleSettings },
  { label: "实验进度", icon: "chart", hint: "查看本班学生的完成情况", View: Students },
  { label: "实验发布", icon: "flask", hint: "安排实验、查看发布状态", View: Publishing },
  { label: "延期申请", icon: "calendar", hint: "审核学生的实验延期申请", View: ExtensionRequests },
  { label: "课程公告", icon: "bell", hint: "向本班学生发送通知", View: CourseAnnouncements },
  { label: "章节资料", icon: "brand", hint: "编辑课程章节和学习材料", View: CourseMaterials },
] as const;

type CourseAction = typeof courseActions[number]["label"] | typeof courseTools[number]["label"];

export function CourseLayout({ children, home = "/" }: { children: ReactNode; home?: string }) {
  const { courseId = "" } = useParams();
  const { pathname, hash, key } = useLocation();
  const navigate = useNavigate();
  const [selection, setSelection] = useState<{ action: CourseAction | null; location: string }>();
  const course = useQuery({ queryKey: keys.teachingCourse(courseId), queryFn: () => teachingApi.course(courseId) });
  const publications = useAgendaPublications(courseId);
  const base = `/courses/${courseId}`;
  const linkedAction = pathname === base + "/enrollments" ? (hash === "#course-invitation" ? "课程邀请码" : "学生名单") :
    pathname === base + "/analytics" ? "成绩分析" : null;
  const action = selection?.location === key ? selection.action : linkedAction;
  const setAction = (action: CourseAction | null) => setSelection({ action, location: key });
  const tool = courseTools.find(entry => entry.label === action);
  const close = () => {
    setAction(null);
    if (linkedAction) navigate(base, { replace: true });
  };
  return <>
    <header className="course-overview-heading">
      <Link className="back" to={home}><TeacherIcon name="left" />返回教师工作台</Link>
      <h1>{course.data?.title ?? "课程教学空间"}</h1>
      {(course.data || publications.data) && <ul className="course-heading-meta" aria-label="课程概况">
        {course.data?.term_name && <li>{course.data.term_name === "Legacy Current Term" ? "当前学期" : course.data.term_name}</li>}
        {course.data && <li><strong>{course.data.active_enrollment_count}</strong> 名学生</li>}
        {publications.data && <li><strong>{publications.data.length}</strong> 个实验</li>}
      </ul>}
    </header>
    <div className="class-grid">
      {course.isSuccess && <div className="course-actions" role="group" aria-label="教学班功能">{courseActions.map(({ label, icon }) =>
        <button key={label} type="button" className="btn" aria-haspopup="dialog" onClick={() => setAction(label)}><TeacherIcon name={icon} />{label}</button>)}</div>}
      <div>
        {course.isError ? <RequestStateView loading={false} error={course.error} onRetry={() => void course.refetch()} empty={false} /> : children}
      </div>
    </div>
    {action && course.isSuccess && <TeacherDialog wide={action !== "教学班管理"} title={action} onClose={close}>
      <ToastProvider>
        {action === "学生名单" && <Enrollments key={courseId} initialSection={linkedAction === "学生名单" ? "requests" : "roster"} />}
        {action === "成绩分析" && <Analytics key={courseId} />}
        {action === "课程邀请码" && <CourseInvitationActions key={courseId} courseId={courseId} courseStatus={course.data.status} />}
        {action === "开发助手" && <CourseAgentSettings key={courseId} courseId={courseId} />}
        {action === "延期申请" && <ExtensionRequests key={courseId} courseId={courseId} />}
        {action === "教学班管理" && <div className="course-tool-grid">{courseTools.map(({ label, icon, hint }) => (
          <button key={label} type="button" className="course-tool-card" onClick={() => setAction(label)}>
            <TeacherIcon name={icon} />
            <span><strong>{label}</strong><small>{hint}</small></span>
          </button>
        ))}</div>}
        {tool && <>
          <div><button type="button" className="text-button" onClick={() => setAction("教学班管理")}><TeacherIcon name="left" />返回教学班管理</button></div>
          <tool.View key={courseId} courseId={courseId} />
        </>}
      </ToastProvider>
    </TeacherDialog>}
  </>;
}

export function CourseOverview() {
  const { courseId = "" } = useParams();
  return <CourseExperimentList key={courseId} courseId={courseId} />;
}

function CourseExperimentList({ courseId }: { courseId: string }) {
  const navigate = useNavigate();
  const client = useQueryClient();
  const toast = useToast();
  const [deadlinePublication, setDeadlinePublication] = useState<Publication | null>(null);
  const [publishTarget, setPublishTarget] = useState<Publication | null>(null);
  const [deadlineValue, setDeadlineValue] = useState("");
  const course = useQuery({ queryKey: keys.teachingCourse(courseId), queryFn: () => teachingApi.course(courseId) });
  const publications = useAgendaPublications(courseId);
  const experiments = publications.data ?? [];
  const reports = usePublicationReports(courseId, experiments);
  const now = usePublicationClock(experiments);
  const publishExperiment = useMutation({
    mutationFn: ({ publication, enrollmentIds }: { publication: typeof experiments[number]; enrollmentIds: string[] }) =>
      teachingApi.publishPublication(courseId, publication.public_id, publication.row_version, enrollmentIds),
    onSuccess: () => { setPublishTarget(null); void client.invalidateQueries({ queryKey: keys.publications(courseId) }); toast.notify("实验已发布"); },
    onError: (error) => toast.notify(error.message, "error"),
  });
  const publish = useMutation({
    mutationFn: () => teachingApi.publishCourse(courseId, String(course.data?.row_version ?? "")),
    onSuccess: () => { void client.invalidateQueries({ queryKey: keys.teachingCourses() }); toast.notify("课程已发布，学生可申请加入"); },
    onError: (error) => toast.notify(error.message, "error"),
  });
  const updateDeadline = useMutation({
    mutationFn: () => {
      if (!deadlinePublication || !deadlineValue) throw new Error("请选择截止时间");
      return teachingApi.updatePublication(courseId, deadlinePublication.public_id,
        { window_end: new Date(`${deadlineValue}:00+08:00`).toISOString() }, deadlinePublication.row_version);
    },
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: keys.publications(courseId) });
      setDeadlinePublication(null);
      toast.notify("提交截止时间已更新");
    },
    onError: (error) => toast.notify(error instanceof Error ? error.message : "截止时间更新失败", "error"),
  });
  const rows = experiments.map((publication, index): ExperimentRow => {
    const released = Boolean(publication.grades_published_at);
    const deadline = publication.window_end ?? publication.assignment_deadline;
    const status = publicationStatus(publication, now);
    const published = ["PUBLISHED", "CLOSED"].includes(publication.status);
    const queue = reports[index]?.data;
    const count = queue?.filter((item) => ["SUBMITTED", "GRADED", "RETURNED"].includes(item.status)).length;
    return {
      id: publication.public_id, title: publication.title, deadline: schoolDateTime(deadline),
      status: status.label, note: released ? "成绩已发布" : undefined,
      tone: status.tone === "blue" ? "info" : status.tone === "warn" || status.tone === "good" ? status.tone : undefined,
      submitted: isReportPublication(publication) && count != null ? `${count}${queue?.length === 500 ? "+" : ""} / ${publication.audience_count ?? "—"}` : "—",
      href: published || released ? reviewLink(courseId, publication.public_id) :
        `/courses/${courseId}/experiments/${publication.public_id}/edit`,
      action: released ? "查看结果" : published ? "查看实验" : "编辑草稿",
      extraAction: <>
        {publication.status === "PUBLISHED" && <button type="button" className="text-button" onClick={() => {
          setDeadlinePublication(publication);
          setDeadlineValue(toSchoolDateTimeLocal(publication.window_end ?? publication.assignment_deadline ?? ""));
        }}>修改截止</button>}
        {publication.allowed_actions?.includes("publish") && <button type="button" className="btn sm"
          disabled={publishExperiment.isPending} onClick={() => setPublishTarget(publication)}>发布</button>}
      </>,
    };
  });
  return <>
    {course.data?.status === "DRAFT" && <div className="page-actions"><Button variant="primary" disabled={publish.isPending} onClick={() => publish.mutate()}>
      {publish.isPending ? "发布中…" : "发布课程"}</Button></div>}
    <ClassExperiments rows={rows} actions={<button type="button" className="btn primary" onClick={() => navigate(`/courses/${courseId}/experiments/new`)}>
      <TeacherIcon name="plus" />新建实验</button>}
      state={publications.isPending ? <p className="empty" role="status">正在读取实验…</p> :
        publications.isError ? <p className="empty" role="alert">无法读取实验。 <button type="button" className="text-button" onClick={() => void publications.refetch()}>重试</button></p> : undefined} />
    {deadlinePublication && <TeacherDialog title="修改提交截止时间" busy={updateDeadline.isPending}
      onClose={() => setDeadlinePublication(null)} actions={<>
        <button type="button" className="btn" disabled={updateDeadline.isPending} onClick={() => setDeadlinePublication(null)}>取消</button>
        <button type="submit" form="publication-deadline-form" className="btn primary" disabled={updateDeadline.isPending || !deadlineValue}>
          {updateDeadline.isPending ? "保存中…" : "保存"}
        </button>
      </>}>
      <form className="fields" id="publication-deadline-form" onSubmit={(event) => { event.preventDefault(); updateDeadline.mutate(); }}>
        <p>实验：<strong>{deadlinePublication.title}</strong></p>
        <label className="deadline-field">新的提交截止时间
          <input className="field" type="datetime-local" required value={deadlineValue}
            min={minimumDeadline(deadlinePublication.window_start)}
            onChange={(event) => setDeadlineValue(event.target.value)} />
        </label>
        <p className="muted">保存后会同步更新学生尚未结束的任务，已单独延期的学生保持原截止时间。</p>
      </form>
    </TeacherDialog>}
    <PublicationAudienceDialog courseId={courseId} open={Boolean(publishTarget)} busy={publishExperiment.isPending}
      onClose={() => setPublishTarget(null)} onConfirm={(enrollmentIds) => {
        if (publishTarget) publishExperiment.mutate({ publication: publishTarget, enrollmentIds });
      }} />
    {reports.some((query) => query.isError) && <p className="empty" role="alert">部分报告提交数暂不可用。 <button type="button" className="text-button"
      onClick={() => reports.forEach((query) => { if (query.isError) void query.refetch(); })}>重试</button></p>}
  </>;
}

function toSchoolDateTimeLocal(value: string) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const parts = new Intl.DateTimeFormat("en-CA", {
    timeZone: "Asia/Shanghai", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  }).formatToParts(date);
  const fields = Object.fromEntries(parts.map(({ type, value }) => [type, value]));
  return `${fields.year}-${fields.month}-${fields.day}T${fields.hour}:${fields.minute}`;
}

function minimumDeadline(value?: string | null) {
  if (!value) return undefined;
  return toSchoolDateTimeLocal(new Date(new Date(value).getTime() + 60_000).toISOString());
}

export function StudentDetail() {
  const { courseId = "" } = useParams();
  return <Panel title={<h2>学生个人数据</h2>}><EmptyState title="个人汇总接口待接入" hint="需要使用稳定学生 ID 查询，不能以姓名关联。请在课程实验进度与发布评审中查看已有任务数据。" /><Link to={`/courses/${courseId}/students`}>返回实验进度</Link></Panel>;
}

export function CourseAnnouncements({ courseId }: { courseId: string }) {
  const toast = useToast();
  const client = useQueryClient();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [pinned, setPinned] = useState(false);
  const announcements = useQuery({
    queryKey: ["course-announcements", courseId],
    queryFn: () => teachingApi.courseResource<Announcement>(courseId, "announcements"),
  });
  const create = useMutation({
    mutationFn: async () => {
      const created = await teachingApi.createAnnouncement(courseId, {
        title: title.trim(), body: body.trim(), pinned,
      });
      await teachingApi.publishAnnouncement(courseId, created.public_id, String(created.row_version ?? "1"));
      return created;
    },
    onSuccess: () => {
      toast.notify("公告已发布，学生进入课程空间即可看到");
      setTitle(""); setBody(""); setPinned(false);
      void announcements.refetch();
      void client.invalidateQueries({ queryKey: ["course-announcements", courseId] });
    },
    onError: (error) => toast.notify(error instanceof Error ? error.message : "公告发布失败", "error"),
  });
  const rows = announcements.data?.rows ?? [];
  return <Panel title={<h2>课程公告</h2>}>
    {rows.length > 0 && <div className="teacher-list">
      {rows.map((item) => <div className="item" key={item.public_id}>
        <div>
          <strong>{item.title}</strong>
          <small>{item.status === "PUBLISHED" ? `已发布 · ${item.published_at ? new Date(item.published_at).toLocaleString("zh-CN") : ""}` : "草稿"}{item.pinned ? " · 置顶" : ""}</small>
        </div>
      </div>)}
    </div>}
    {!rows.length && !announcements.isLoading && <p className="subtle">还没有公告。学生不会收到任何课程通知。</p>}
    <label style={{ display: "block", maxWidth: 680 }}>公告标题<input className="field" value={title} maxLength={160} onChange={(e) => setTitle(e.target.value)} placeholder="例如：随堂练习 11 月 19 日截止" /></label>
    <label style={{ display: "block", maxWidth: 680 }}>公告正文<textarea className="field" rows={4} value={body} onChange={(e) => setBody(e.target.value)} placeholder="写清楚要做什么、什么时候截止、有问题找谁。" /></label>
    <label style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <input type="checkbox" checked={pinned} onChange={(e) => setPinned(e.target.checked)} /> 置顶这条公告
    </label>
    {(title.trim() || body.trim()) ? <div className="section" aria-label="学生看到的预览">
      <p className="subtle">学生将看到：</p>
      <div className="panel" style={{ padding: 14 }}>
        <strong>{title.trim() || "（公告标题）"}</strong>
        <p style={{ whiteSpace: "pre-wrap", margin: "6px 0 0" }}>{body.trim() || "（公告正文）"}</p>
      </div>
    </div> : null}
    <Button variant="primary" disabled={!title.trim() || create.isPending} onClick={() => create.mutate()}>
      {create.isPending ? "发布中…" : "发布公告"}
    </Button>
  </Panel>;
}
