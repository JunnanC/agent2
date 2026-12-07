import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { assessmentApi, taskApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, ErrorState, Modal, PageHeader, Panel, RequestStateView, StatusBadge, useToast } from "@edu/ui";
import { formatDateTime, studentTaskAccess, studentTaskStatus, taskStatusTone } from "@/lib/task-format";
import { AssessmentReview } from "@/components/assessment-review";
import { CourseAgent } from "@/components/course-agent";

export function TaskDetail() {
  const { taskId = "" } = useParams();
  const toast = useToast();
  const [extensionOpen, setExtensionOpen] = useState(false);
  const [extensionReason, setExtensionReason] = useState("");
  const [extensionDeadline, setExtensionDeadline] = useState("");
  const task = useQuery({ queryKey: keys.task(taskId), queryFn: () => taskApi.detail(taskId) });
  const extensions = useQuery({
    queryKey: ["task-extensions", taskId],
    queryFn: () => taskApi.extensions(taskId),
    enabled: Boolean(taskId),
  });
  const assessment = useQuery({
    queryKey: keys.assessment(taskId),
    queryFn: () => assessmentApi.get(taskId),
    enabled: Boolean(task.data?.assessment_available
      && (!task.data.window_start || Date.now() >= Date.parse(task.data.window_start))),
  });
  const extension = useMutation({
    mutationFn: () => taskApi.requestExtension(taskId, {
      reason: extensionReason.trim(), requested_deadline: new Date(extensionDeadline).toISOString(),
    }, task.data?.row_version ?? ""),
    onSuccess: () => {
      toast.notify("延期申请已提交，等待审核");
      setExtensionOpen(false); setExtensionReason("");
      void Promise.all([task.refetch(), extensions.refetch()]);
    },
    onError: (error) => toast.notify(error instanceof Error ? error.message : "延期申请失败，请稍后重试", "error"),
  });
  if (task.isLoading) return <Panel><RequestStateView loading error={null} empty={false} emptyState={null} /></Panel>;
  if (task.error) return <Panel><ErrorState error={task.error} onRetry={() => void task.refetch()} title="无法读取任务" /></Panel>;
  const current = task.data;
  if (!current) return null;
  const review = assessment.data?.review_only ? assessment.data : undefined;
  const action = studentTaskAccess(current);
  const pendingExtension = extensions.data?.find(item => item.status === "PENDING");
  const canExtend = !review && !pendingExtension
    && current.allowed_actions.some(action => ["extension", "request_extension"].includes(action));
  const validDeadline = Boolean(extensionDeadline && Number.isFinite(Date.parse(extensionDeadline))
    && Date.parse(extensionDeadline) > Math.max(Date.now(), Date.parse(current.effective_deadline ?? "") || 0));
  return <>
    <PageHeader title={current.title} actions={<>
      <Link className="btn" to="/experiments">返回实验列表</Link>
      {current.course_id && <Link className="btn" to={`/courses/${current.course_id}`}>返回教学班</Link>}
      {!review && action.href.endsWith("/assessment") && <Link className="btn primary" to={action.href}>{action.label}</Link>}
    </>} />
    <Panel>
      <StatusBadge tone={taskStatusTone(current.status)}>{current.submitted_at ? "已提交" : review ? "已截止" : studentTaskStatus(current)}</StatusBadge>
      <p>开放 {formatDateTime(current.window_start)} · 截止 {formatDateTime(current.effective_deadline)}</p>
      {extensions.isPending && <p role="status">正在读取延期申请…</p>}
      {extensions.isError && <ErrorState error={extensions.error} title="无法读取延期申请"
        onRetry={() => void extensions.refetch()} />}
      {Boolean(extensions.data?.length) && <section aria-label="延期申请记录">
        <h2>延期申请记录</h2>
        <ul className="plain-list">{extensions.data?.map(item => <li key={item.public_id}>
          <p {...(item.status === "PENDING" ? { role: "status" } : {})}>
            <strong>{({ PENDING: "延期申请待审核", APPROVED: "延期申请已批准", REJECTED: "延期申请已拒绝", CANCELLED: "延期申请已取消" })[item.status]}</strong>
            ：申请至 {formatDateTime(item.requested_deadline)}。
          </p>
          <p className="subtle">申请时间：{formatDateTime(item.created_at)} · 原截止：{formatDateTime(item.original_deadline)}</p>
          <p>申请原因：{item.reason || "未填写"}</p>
          {item.status === "APPROVED" && item.effective_deadline && <p>本次批准至：{formatDateTime(item.effective_deadline)}</p>}
          {item.decisions.map(decision => <p key={decision.public_id}>
            {decision.decision === "APPROVE" ? "批准" : "拒绝"}时间：{formatDateTime(decision.created_at)}
            <span> · 教师备注：{decision.reason || "未填写"}</span>
          </p>)}
        </li>)}</ul>
      </section>}
      {!review && assessment.isFetching && action.label === "查看答卷" && <p role="status">正在载入答卷…</p>}
      {!review && assessment.isError && action.label === "查看答卷" && <ErrorState error={assessment.error}
        onRetry={() => void assessment.refetch()} title="无法读取答卷" />}
      {!review && action.label !== "查看答卷" && (current.assessment_available
        ? <p>{current.workspace_available ? "选择题、编程题和实验报告分别保存、计分，完成后整体提交。" : "进入答题页面查看作答与提交记录。"}</p>
        : <p role="status">此任务使用已停用的工作区格式，请联系教师重新发布。</p>)}
      {current.blockers.map((blocker, index) => <p key={index}>{blocker.reason ?? blocker.detail ?? blocker.code}</p>)}
      {canExtend && <Button disabled={!extensions.isSuccess} onClick={() => setExtensionOpen(true)}>申请延期</Button>}
    </Panel>
    {review && <AssessmentReview key={taskId} taskId={taskId} data={review} />}
    {!review && current.course_id && <CourseAgent key={taskId} courseId={current.course_id} taskId={taskId} />}
    <Modal open={extensionOpen} onClose={() => setExtensionOpen(false)} eyebrow="申请延期" title="申请任务延期"
      actions={<><Button onClick={() => setExtensionOpen(false)}>取消</Button><Button variant="primary" disabled={!extensionReason.trim() || !validDeadline || extension.isPending} onClick={() => extension.mutate()}>提交延期申请</Button></>}>
      <label className="form-label" htmlFor="extension-deadline">申请延期至</label>
      <input id="extension-deadline" className="field" type="datetime-local" value={extensionDeadline}
        onChange={event => setExtensionDeadline(event.target.value)} />
      <p className="subtle">请选择晚于当前截止时间的日期和时间。</p>
      <label className="form-label" htmlFor="extension-reason">申请原因</label>
      <textarea id="extension-reason" className="field" rows={3} value={extensionReason} onChange={event => setExtensionReason(event.target.value)} />
    </Modal>
  </>;
}
