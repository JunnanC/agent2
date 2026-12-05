import { ReleasedGradeBoard } from "@/components/released-grade-board";
import { GradeAnalysis } from "./grade-analysis";
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { teachingApi } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import {
  Metric, Panel, RequestStateView, StatusBadge,
} from "@edu/ui";
import "./analytics.css";

const sections = [["grades", "已发布成绩"], ["history", "历史成绩与补做"], ["completion", "完成情况"]] as const;

export function Analytics() {
  const { courseId = "" } = useParams();
  const [section, setSection] = useState<typeof sections[number][0]>("grades");

  const publications = useQuery({
    queryKey: keys.publications(courseId, {}),
    queryFn: () => teachingApi.publications(courseId, {}),
  });
  const progress = useQuery({
    queryKey: keys.teachingProgress(courseId, { scope: "all" }),
    queryFn: () => teachingApi.progress(courseId, { page_size: 100 }),
  });
  const rows = useMemo(() => progress.data?.rows ?? [], [progress.data]);

  const derived = useMemo(() => {
    let done = 0;
    let total = 0;
    for (const row of rows) {
      total += 1;
      if (["COMPLETED", "APPROVED"].includes(row.status)) done += 1;
    }
    const completion = total > 0 ? Math.round((done / total) * 100) : null;
    const perPublication = (publications.data?.rows ?? []).map((publication) => {
      const pubRows = rows.filter((row) => row.publication_id === publication.public_id);
      const pubDone = pubRows.filter((row) => ["COMPLETED", "APPROVED"].includes(row.status)).length;
      const rate = pubRows.length ? Math.round((pubDone / pubRows.length) * 100) : null;
      return {
        key: publication.public_id,
        title: publication.title,
        students: publication.audience_count ?? pubRows.length,
        rate,
        attention: rate != null && rate < 60,
      };
    });
    return { completion, perPublication };
  }, [rows, publications.data]);

  const attentionCount = derived.perPublication.filter((item) => item.attention).length;

  return (
    <>
      <div className="course-actions" role="group" aria-label="成绩分析视图">
        {sections.map(([id, label]) => <button key={id} className="btn sm" type="button" aria-pressed={section === id}
          onClick={() => setSection(id)}>{label}</button>)}
      </div>
      {section === "grades" && <ReleasedGradeBoard key={courseId} courseId={courseId} />}
      {section === "history" && <GradeAnalysis key={courseId} courseId={courseId} />}
      {section === "completion" && <>
      <div className="tab-head">
        <h2>完成情况</h2>
      </div>
      <Panel className="section">
        <RequestStateView loading={progress.isLoading && !rows.length}
          error={progress.error ?? publications.error}
          onRetry={() => { void progress.refetch(); void publications.refetch(); }}
          empty={false} emptyState={null}>
          <div className="metric-strip completion-metrics">
            <Metric label="平均完成率" value={derived.completion != null ? `${derived.completion}%` : "—"} icon="chart"
              sub="全部实验任务" />
            <Metric label="需要关注的实验" value={String(attentionCount)} icon="alert-triangle"
              sub="完成率低于 60%" />
          </div>
        </RequestStateView>
      </Panel>

      <div className="section">
        <Panel title={<h2>各实验完成情况</h2>}>
          <RequestStateView
            loading={publications.isLoading}
            error={publications.error}
            onRetry={() => void publications.refetch()}
            empty={!derived.perPublication.length}
            emptyState={(
              <div className="state-block">
                <strong>暂无实验发布</strong>
                <p>实验发布并产生任务后，这里按实验展示完成率。</p>
              </div>
            )}
          >
            <div>
              {derived.perPublication.map((item) => (
                <div className="item" key={item.key}>
                  <div style={{ minWidth: 0 }}>
                    <strong>{item.title}</strong>
                    <small>{item.students} 名学生{item.rate != null ? ` · ${item.rate}% 完成` : ""}</small>
                  </div>
                  <StatusBadge tone={item.attention ? "warn" : "good"}>
                    {item.attention ? "需关注" : "稳定"}
                  </StatusBadge>
                </div>
              ))}
            </div>
          </RequestStateView>
        </Panel>
      </div>
      </>}
    </>
  );
}
