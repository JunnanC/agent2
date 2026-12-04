import { Link, Navigate, useSearchParams, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { teachingApi } from "@edu/api-client";
import { RequestStateView } from "@edu/ui";
import { reviewLink } from "@/lib/teaching-agenda";
import { AssessmentReviews } from "@/components/assessment-reviews";
import { AssessmentReportReview } from "@/components/assessment-report-review";
import { LabGradeRelease } from "@/components/lab-grade-release";

function useReviewTaskPublication(courseId: string, taskId: string) {
  return useQuery({
    queryKey: ["review-task-publication", courseId, taskId],
    queryFn: async () => {
      const tasks = await teachingApi.progress(courseId, { q: taskId });
      return tasks.rows.find((task) => task.public_id === taskId)?.publication_id ?? null;
    },
    enabled: Boolean(taskId),
  });
}

export function LegacyReviewLink() {
  const { courseId = "" } = useParams();
  const [searchParams] = useSearchParams();
  const taskId = searchParams.get("task") ?? "";
  const taskPublication = useReviewTaskPublication(courseId, taskId);
  if (taskId && taskPublication.isPending) return <p role="status">正在定位实验…</p>;
  const target = taskPublication.data
    ? reviewLink(courseId, taskPublication.data, { taskId, reports: searchParams.get("tab") === "reports" })
    : `/courses/${courseId}`;
  return <Navigate to={target} replace />;
}

export function Reviews() {
  const { courseId = "", publicationId = "" } = useParams();
  const [searchParams, setSearchParams] = useSearchParams();
  const taskId = searchParams.get("task") ?? "";
  const reports = searchParams.get("tab") === "reports";
  const experiment = useQuery({
    queryKey: ["review-publication", courseId, publicationId],
    queryFn: () => teachingApi.publication(courseId, publicationId),
    enabled: Boolean(publicationId),
  });
  const taskPublication = useReviewTaskPublication(courseId, taskId);
  if (!publicationId) return <Navigate to={`/courses/${courseId}`} replace />;
  const direct = experiment.data?.direct_assessment ?? !experiment.data?.template_version_id;
  function selectTab(showReports: boolean) {
    const next = new URLSearchParams(searchParams);
    if (showReports) next.set("tab", "reports");
    else next.delete("tab");
    setSearchParams(next);
  }
  const props = { courseId, publicationId, initialTaskId: taskPublication.data === publicationId ? taskId : "" };
  const key = `${courseId}:${publicationId}:${taskId}`;
  return <>
    <header className="review-experiment-heading">
      <Link className="back" to={`/courses/${courseId}`}>‹ 返回实验列表</Link>
      <h2>{experiment.data?.title ?? "实验评审"}</h2>
    </header>
    <RequestStateView loading={experiment.isPending || (Boolean(taskId) && taskPublication.isPending)}
      error={experiment.error} onRetry={() => void experiment.refetch()} empty={false}>
      {direct && <LabGradeRelease courseId={courseId} publicationId={publicationId} />}
      <nav className="page-actions assessment-review-tabs" aria-label="实验评审">
        <button className="btn" type="button" aria-pressed={!reports} onClick={() => selectTab(false)}>学生答卷</button>
        <button className="btn" type="button" aria-pressed={reports} onClick={() => selectTab(true)}>实验报告</button>
      </nav>
      {reports ? <AssessmentReportReview key={key} {...props} direct={direct} /> : <AssessmentReviews key={key} {...props} />}
    </RequestStateView>
  </>;
}
