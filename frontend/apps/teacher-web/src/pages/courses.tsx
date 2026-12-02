import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { useState } from "react";
import { teachingApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, Modal, Breadcrumbs, PageHeader, Panel, RequestStateView, useToast } from "@edu/ui";
import { CourseInvitation } from "@/components/course-invitation";
import { COURSE_STATUS_LABEL, apiErrorMessage } from "@/lib/format";

export function Courses() {
  const toast = useToast();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [createOpen, setCreateOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [summary, setSummary] = useState("");
  const [scheduled, setScheduled] = useState(true);
  const [slot, setSlot] = useState({ weekday: 1, start_period: 1, end_period: 2, week_start: 1, week_end: 16, classroom: "" });
  const [visibility, setVisibility] = useState<"PUBLIC" | "UNLISTED">("UNLISTED");

  const courses = useQuery({ queryKey: keys.teachingCourses({}), queryFn: () => teachingApi.courses({ page_size: 100 }) });

  const create = useMutation({
    mutationFn: () => teachingApi.createCourse({ title: title.trim(), summary: summary.trim(), visibility, enrollment_mode: "APPROVAL", schedules: scheduled ? [slot] : [] }),
    onSuccess: (course) => {
      toast.notify(`课程「${course.title}」已创建`);
      setCreateOpen(false);
      setTitle(""); setSummary("");
      void courses.refetch();
      navigate(`/courses/${course.public_id}`);
    },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  return (
    <>
      <Breadcrumbs items={[]} current="我的课程" />
      <PageHeader title="我的课程" actions={<Button variant="primary" onClick={() => setCreateOpen(true)}>新建课程</Button>} />
      <Panel className="courses-browser">
        <RequestStateView
          loading={courses.isLoading}
          error={courses.error}
          onRetry={() => void courses.refetch()}
          empty={!courses.data?.rows.length}
          emptyState={(
            <div className="state-block">
              <strong>还没有课程</strong>
              <p>创建课程后，可邀请学生并配置实验。</p>
              <Button variant="primary" onClick={() => setCreateOpen(true)}>新建课程</Button>
            </div>
          )}
        >
          <div className="page-actions"><input className="field" style={{ maxWidth: 320 }} aria-label="搜索课程" placeholder="搜索课程" value={search} onChange={e => setSearch(e.target.value)} /></div>
          <div className="teacher-courses">{(courses.data?.rows ?? []).filter(course => `${course.title} ${course.code}`.includes(search.trim())).map(course => <article className="teacher-course" key={course.public_id}><small>{course.code} · {COURSE_STATUS_LABEL[course.status] ?? course.status}</small><h2>{course.title}</h2><p className="subtle">{course.summary || "暂无课程简介"}</p><p>{course.active_enrollment_count} 名学生</p><CourseInvitation courseId={course.public_id} /><footer><Link to={`/courses/${course.public_id}/analytics`}>教学分析</Link><Link className="btn primary" to={`/courses/${course.public_id}`}>进入课程</Link></footer></article>)}</div>
        </RequestStateView>
      </Panel>

      <Modal open={createOpen} onClose={() => setCreateOpen(false)} eyebrow="课程"
        title="新建课程"
        actions={(
          <>
            <Button onClick={() => setCreateOpen(false)}>取消</Button>
            <Button variant="primary" disabled={!title.trim() || create.isPending} onClick={() => create.mutate()}>
              {create.isPending ? "创建中…" : "创建课程"}
            </Button>
          </>
        )}>
        <label className="form-label" htmlFor="c-title">课程名称 <span>必填</span></label>
        <input id="c-title" className="field" value={title} onChange={(event) => setTitle(event.target.value)} />
        <p className="subtle">课程代码在创建后自动生成。</p>
        <label className="form-label" htmlFor="c-summary">课程简介 <span>选填</span></label>
        <textarea id="c-summary" className="field" rows={3} value={summary} onChange={(event) => setSummary(event.target.value)} />
        <label className="form-label"><input type="checkbox" checked={scheduled} onChange={event => setScheduled(event.target.checked)} /> 设置上课时间</label>
        {scheduled && <div className="lab-fields">
          <label>星期<select className="field" value={slot.weekday} onChange={e => setSlot({ ...slot, weekday: Number(e.target.value) })}>{["一", "二", "三", "四", "五", "六", "日"].map((day, index) => <option value={index + 1} key={day}>星期{day}</option>)}</select></label>
          {([["start_period", "开始节次"], ["end_period", "结束节次"], ["week_start", "开始周"], ["week_end", "结束周"]] as const).map(([key, label]) => <label key={key}>{label}<input className="field" type="number" min={1} max={key.includes("period") ? 24 : 60} value={slot[key]} onChange={e => setSlot({ ...slot, [key]: Number(e.target.value) })} /></label>)}
          <label>教室<input className="field" value={slot.classroom} onChange={e => setSlot({ ...slot, classroom: e.target.value })} /></label>
        </div>}
        <label className="form-label" htmlFor="c-visibility">课程可见性</label>
        <select id="c-visibility" className="field" value={visibility} onChange={(event) => setVisibility(event.target.value as typeof visibility)}>
          <option value="UNLISTED">不公开展示</option><option value="PUBLIC">公开展示</option>
        </select>
        <p className="subtle">教师邀请直接加入；学生使用邀请码申请，需教师审核。</p>
      </Modal>
    </>
  );
}
