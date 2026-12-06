import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { assessmentPartLabel, teachingApi } from "@edu/api-client";
import { partStatus } from "@/lib/assessment-status";
import { Panel, RequestStateView, EmptyState } from "@edu/ui";
import { allPages } from "@/lib/all-pages";
import { TASK_STATUS_LABEL } from "@/lib/format";
import { reviewLink } from "@/lib/teaching-agenda";

export function GradeAnalysis({ courseId }: { courseId: string }) {
  const [publication, setPublication] = useState("");
  const [experimentSearch, setExperimentSearch] = useState("");
  const data = useQuery({
    queryKey: ["course-grade-analysis", courseId],
    queryFn: async () => {
      const [publications, tasks] = await Promise.all([
        allPages(page => teachingApi.publications(courseId, { page })),
        allPages(page => teachingApi.progress(courseId, { page, page_size: 100 })),
      ]);
      return { publications, tasks };
    },
  });
  const tasks = (data.data?.tasks ?? []).filter(t => !t.retake_of_task_id
    && (!publication || t.publication_id === publication));
  const visibleTasks = tasks.filter(task =>
    !experimentSearch.trim()
    || `${task.student_name ?? ""} ${task.student_id ?? ""}`.toLocaleLowerCase()
      .includes(experimentSearch.trim().toLocaleLowerCase()),
  );
  return <Panel title={<h2>实验成绩与任务</h2>} actions={<div className="page-actions">
    <select className="field" aria-label="选择成绩统计实验" value={publication}
      onChange={(event) => setPublication(event.target.value)}>
      <option value="">全部实验</option>
      {data.data?.publications.filter(p => !p.retake_of_publication_id).map(p =>
        <option key={p.public_id} value={p.public_id}>{p.title}</option>)}
    </select>
    <input className="field" type="search" aria-label="搜索全部实验中的学生" placeholder="搜索学生姓名或学号"
      value={experimentSearch} onChange={(event) => setExperimentSearch(event.target.value)} />
  </div>}>
    <RequestStateView loading={data.isLoading} error={data.error} onRetry={() => void data.refetch()}
      empty={!tasks.length} emptyState={<EmptyState title="暂无已分配实验任务" />}>
      <div className="teacher-summary">
        <div><span>应提交任务</span><strong>{tasks.length}</strong></div>
        <div><span>未完成任务</span><strong>{tasks.filter(t => !["COMPLETED", "APPROVED"].includes(t.status ?? "")).length}</strong></div>
      </div>
      <div className="table-wrap"><table className="table"><thead><tr>
        <th>学生</th><th>实验</th><th>任务状态</th><th>成绩</th><th />
      </tr></thead><tbody>
        {visibleTasks.map(t => <tr key={t.public_id}>
          <td>{t.student_name ?? "—"}</td><td>{t.title}</td><td>{TASK_STATUS_LABEL[t.status ?? ""] ?? t.status}</td>
          <td>{t.parts?.length ? t.parts.map(part => <div key={part.kind}>
            {assessmentPartLabel[part.kind]} · {part.score == null ? "—" : `${part.score} / ${part.max_score}`} · {partStatus[part.status]}
            {part.score_cap < Number(part.max_score) && ` · 上限 ${part.score_cap}`}
          </div>) : (t.score ?? "—")}</td>
          <td>{t.publication_id && t.public_id && (t.workspace_available || t.parts?.length
            ? <Link to={reviewLink(courseId, t.publication_id, { taskId: t.public_id, reports: true })}>分项成绩与评审</Link>
            : <Link to={reviewLink(courseId, t.publication_id, { taskId: t.public_id, reports: false })}>编程与报告评审</Link>)}</td>
        </tr>)}
      </tbody></table></div>
      {!visibleTasks.length && <p className="subtle">没有匹配的学生实验。</p>}
    </RequestStateView>
  </Panel>;
}
