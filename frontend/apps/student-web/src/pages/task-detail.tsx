import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { assessmentApi, taskApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { ErrorState, PageHeader, Panel, RequestStateView, StatusBadge } from "@edu/ui";
import { formatDateTime, studentTaskAccess, studentTaskStatus, taskStatusTone } from "@/lib/task-format";
import { AssessmentReview } from "@/components/assessment-review";
import { CourseAgent } from "@/components/course-agent";

export function TaskDetail() {
  const { taskId = "" } = useParams();
  const task = useQuery({ queryKey: keys.task(taskId), queryFn: () => taskApi.detail(taskId) });
  const assessment = useQuery({
    queryKey: keys.assessment(taskId),
    queryFn: () => assessmentApi.get(taskId),
    enabled: Boolean(task.data?.assessment_available
      && (!task.data.window_start || Date.now() >= Date.parse(task.data.window_start))),
  });
  if (task.isLoading) return <Panel><RequestStateView loading error={null} empty={false} emptyState={null} /></Panel>;
  if (task.error) return <Panel><ErrorState error={task.error} onRetry={() => void task.refetch()} title="无法读取任务" /></Panel>;
  const current = task.data;
  if (!current) return null;
  const review = assessment.data?.review_only ? assessment.data : undefined;
  const action = studentTaskAccess(current);
  return <>
    <PageHeader title={current.title} actions={<>
      <Link className="btn" to="/experiments">返回实验列表</Link>
      {current.course_id && <Link className="btn" to={`/courses/${current.course_id}`}>返回教学班</Link>}
      {!review && action.href.endsWith("/assessment") && <Link className="btn primary" to={action.href}>{action.label}</Link>}
    </>} />
    <Panel>
      <StatusBadge tone={taskStatusTone(current.status)}>{current.submitted_at ? "已提交" : review ? "已截止" : studentTaskStatus(current)}</StatusBadge>
      <p>开放 {formatDateTime(current.window_start)} · 截止 {formatDateTime(current.effective_deadline)}</p>
      {!review && assessment.isFetching && action.label === "查看答卷" && <p role="status">正在载入答卷…</p>}
      {!review && assessment.isError && action.label === "查看答卷" && <ErrorState error={assessment.error}
        onRetry={() => void assessment.refetch()} title="无法读取答卷" />}
      {!review && action.label !== "查看答卷" && (current.assessment_available
        ? <p>{current.workspace_available ? "选择题、编程题和实验报告分别保存、计分，完成后整体提交。" : "进入答题页面查看作答与提交记录。"}</p>
        : <p role="status">此任务使用已停用的工作区格式，请联系教师重新发布。</p>)}
      {current.blockers.map((blocker, index) => <p key={index}>{blocker.reason ?? blocker.detail ?? blocker.code}</p>)}
    </Panel>
    {review && <AssessmentReview key={taskId} taskId={taskId} data={review} />}
    {!review && current.course_id && <CourseAgent key={taskId} courseId={current.course_id} taskId={taskId} />}
  </>;
}
