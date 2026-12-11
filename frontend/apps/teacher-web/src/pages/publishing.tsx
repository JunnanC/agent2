import { useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, Navigate, useParams, useSearchParams, useNavigate } from "react-router-dom";
import { assessmentPartsApi, teachingApi } from "@edu/api-client";
import type { Publication } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import {
  ConfirmDialog, EmptyState, Panel, RequestStateView, StatusBadge, useToast,
} from "@edu/ui";
import { LabEnvironments, TestLabEnvironment } from "@/components/lab-environments";
import { PublishedCases } from "@/components/published-cases";
import { PRECHECK_STATUS_LABEL, apiErrorMessage, formatDateTime } from "@/lib/format";
import { publicationStatus, usePublicationClock } from "@/lib/publication-status";
import { precheckFailureMessage } from "@/lib/precheck-errors";
import { allPages } from "@/lib/all-pages";
import { PublicationAudienceDialog } from "@/components/publication-audience-dialog";
import { usePublicationPublisher } from "@/lib/use-publication-publisher";

interface PrecheckStage {
  status: string;
  message?: string;
}

export function Publishing() {
  const { courseId = "" } = useParams();
  const [params] = useSearchParams();
  const templateId = params.get("template");
  if (templateId) return <Navigate replace to={`/courses/${courseId}/templates/${encodeURIComponent(templateId)}/edit`} />;
  return <PublicationList courseId={courseId} />;
}

function PublicationList({ courseId }: { courseId: string }) {
  const toast = useToast();
  const [withdrawTarget, setWithdrawTarget] = useState<Publication | null>(null);
  const [closeTarget, setCloseTarget] = useState<Publication | null>(null);
  const [publishTarget, setPublishTarget] = useState<Publication | null>(null);
  const navigate = useNavigate();
  const [environmentsOpen, setEnvironmentsOpen] = useState(false);

  const publications = useQuery({
    queryKey: keys.publications(courseId, {}),
    queryFn: () => teachingApi.publications(courseId, {}),
  });

  const rows = useMemo(() => publications.data?.rows ?? [], [publications.data]);
  const chapters = useQuery({
    queryKey: ["lab-design-chapters", courseId],
    queryFn: () => allPages(page => teachingApi.courseResource<{ public_id: string; title: string }>(courseId, "chapters", { page })),
  });

  /** 预检面板：取第一门待处理发布（DRAFT/PRECHECK/READY）的最新预检运行 */
  const pendingPublication = rows.find((row) => row.template_version_id
    && ["DRAFT", "PRECHECK", "READY"].includes(row.status));
  const pendingVersionId = pendingPublication?.template_version_id ?? "";
  const precheckRuns = useQuery({
    queryKey: keys.precheckRuns(pendingVersionId),
    queryFn: () => teachingApi.precheckRuns(courseId, pendingVersionId),
    enabled: Boolean(pendingVersionId),
    refetchInterval: (query) => {
      const data = query.state.data as { rows?: Array<{ status?: string }> };
      const status = data?.rows?.[0]?.status;
      return ["QUEUED", "RUNNING", "RETRY"].includes(String(status ?? "")) ? 4000 : false;
    },
  });
  const latestPrecheck = precheckRuns.data?.rows?.[0];
  const precheckStages: PrecheckStage[] = (latestPrecheck?.stage_results ?? []).map((stage) => ({ message: stage.stage, status: stage.result === "PASSED" ? "SUCCEEDED" : stage.result }));
  const precheckPassed = precheckStages.filter((stage) => stage.status === "SUCCEEDED").length;
  const precheckTotal = precheckStages.length;

  const now = usePublicationClock(rows);
  const counts = new Map<string, number>([["待开放", 0], ["进行中", 0], ["已截止", 0], ["已关闭", 0], ["已撤回", 0]]);
  for (const row of rows) {
    const { label } = publicationStatus(row, now);
    counts.set(label, (counts.get(label) ?? 0) + 1);
  }

  const invalidate = () => void publications.refetch();
  const templateUpload = useMutation({
    mutationFn: ({ publication, file }: { publication: Publication; file: File }) =>
      assessmentPartsApi.uploadTemplate(courseId, publication.public_id, file, publication.row_version),
    onSuccess: () => { toast.notify("报告模板已上传"); invalidate(); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const publishPublication = usePublicationPublisher(courseId);
  const publish = useMutation({
    mutationFn: ({ target, enrollmentIds }: { target: Publication; enrollmentIds: string[] }) =>
      publishPublication(target, enrollmentIds),
    onSuccess: () => { setPublishTarget(null); toast.notify("发布作业已提交，可查看进度"); invalidate(); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const withdraw = useMutation({
    mutationFn: (target: Publication) =>
      teachingApi.withdrawPublication(courseId, target.public_id, target.row_version),
    onSuccess: () => { toast.notify("实验已撤回"); setWithdrawTarget(null); invalidate(); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const close = useMutation({
    mutationFn: (target: Publication) =>
      teachingApi.closePublication(courseId, target.public_id, target.row_version),
    onSuccess: () => { toast.notify("实验已关闭"); setCloseTarget(null); invalidate(); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const runPrecheck = useMutation({
    mutationFn: async (versionId: string) => {
      // The precheck endpoint requires If-Match; refresh the version row first.
      const version = await teachingApi.templateVersion(courseId, versionId);
      if (["PUBLISHED", "PRECHECK_PASSED"].includes(version.status)) return { reused: true };
      return teachingApi.precheck(courseId, versionId, version.row_version);
    },
    onSuccess: (result) => { toast.notify("reused" in result ? "该模板版本已通过预检，可直接发布实验" : "预检作业已提交，进度见预检状态"); void precheckRuns.refetch(); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  return (
    <>
      <div className="tab-head">
        <h2>实验发布</h2>
        <div className="page-actions">
          <button type="button" className="btn" onClick={() => setEnvironmentsOpen(true)}>实验环境</button>
          <button type="button" className="btn primary" onClick={() => navigate(`/courses/${courseId}/experiments/new`)}>新建实验</button>
        </div>
      </div>

      <Panel>
        {rows.length > 0 && <p className="subtle" role="status" aria-label="实验状态统计">
          {[...counts].filter(([label, count]) => count > 0 || label === "进行中" || label === "已截止")
            .map(([label, count]) => `${label} ${count}`).join(" · ")}
        </p>}
        <RequestStateView
          loading={publications.isLoading}
          error={publications.error}
          onRetry={() => invalidate()}
          empty={!rows.length}
          emptyState={(
            <EmptyState
              title="暂无实验发布"
              hint="设置实验指导、题目、分值和截止时间后发布给本教学班。"
              action={<button type="button" className="btn primary" onClick={() => navigate(`/courses/${courseId}/experiments/new`)}>新建实验</button>}
            />
          )}
        >
          <ul className="publication-list" aria-label="实验发布列表">
            {rows.map((row) => {
              const allowed = row.allowed_actions ?? [];
              const status = publicationStatus(row, now);
              const direct = !row.template_version_id;
              const environmentId = "environment_id" in row && typeof row.environment_id === "string"
                ? row.environment_id : "";
              return (
                <li className="publication-row" key={row.public_id}>
                  <div className="publication-title">
                    <strong>{row.title}</strong>
                    <small>{row.course_chapter_id
                      ? chapters.data?.find(chapter => chapter.public_id === row.course_chapter_id)?.title
                        ?? (chapters.isPending ? "所属章节读取中" : chapters.isError ? "所属章节读取失败" : "原所属章节已不可用")
                      : "未分配章节"}</small>
                    {row.template_name && <small>{row.template_name}{row.version_no ? ` · v${row.version_no}` : ""}</small>}
                    {row.report_template && <small className="publication-file" title={row.report_template.file_name}>报告模板：{row.report_template.file_name}</small>}
                  </div>
                  <div className="publication-window" aria-label="时间窗口">
                    {row.window_start ? <>
                      <span>开放 {formatDateTime(row.window_start)}</span>
                      <span>截止 {formatDateTime(row.window_end)}</span>
                      {row.assignment_deadline && row.assignment_deadline !== row.window_end && <span>分配截止 {formatDateTime(row.assignment_deadline)}</span>}
                    </> : <span>时间待设置</span>}
                  </div>
                  <div className="publication-state">
                    <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
                    {row.grades_published_at && <small>成绩已发布</small>}
                    {row.status === "FAILED" && row.publication_error ? (
                      <small style={{ display: "block", color: "var(--red)" }}>
                        {row.publication_error.message ?? row.publication_error.code}
                      </small>
                    ) : null}
                    {row.audience_count != null && <small>{row.audience_count} 名学生</small>}
                  </div>
                  <div className="publication-actions">
                    {direct && row.status !== "DRAFT" && <PublishedCases courseId={courseId} publicationId={row.public_id} />}
                    {(!direct || row.status !== "DRAFT") && <Link className="btn sm"
                      to={`/courses/${courseId}/publishing/${row.public_id}/reviews${direct ? "?tab=reports&direct=1" : ""}`}>报告与评审</Link>}
                    {direct && row.status === "DRAFT" && <button type="button" className="btn sm"
                      onClick={() => navigate(`/courses/${courseId}/experiments/${row.public_id}/edit`)}>编辑草稿</button>}
                    {direct && environmentId && <TestLabEnvironment courseId={courseId}
                      environmentId={environmentId} publicationId={row.public_id} />}
                    {["DRAFT", "PUBLISH_FAILED"].includes(row.status) && (!direct || row.report_required) && <label className="btn sm" aria-label={`${row.title}的报告模板`}>
                      <span>{row.report_template ? "替换报告模板" : "上传报告模板"}</span>
                      <input type="file" accept={direct ? ".docx" : ".docx,.pdf,.md,.txt"} className="report-template-file-input"
                        aria-label={`上传 ${row.title} 的报告模板`} disabled={templateUpload.isPending}
                        onChange={(event) => {
                          const file = event.currentTarget.files?.[0];
                          event.currentTarget.value = "";
                          if (file) templateUpload.mutate({ publication: row, file });
                        }} />
                    </label>}
                    {!direct && row.status === "DRAFT" ? (
                      <button type="button" className="btn sm" disabled={runPrecheck.isPending}
                        onClick={() => row.template_version_id && runPrecheck.mutate(row.template_version_id)}>
                        {runPrecheck.isPending ? "提交中…" : "检查预检状态"}
                      </button>
                    ) : null}
                    {allowed.includes("publish") ? (
                      <button type="button" className="btn sm primary" disabled={publish.isPending || templateUpload.isPending}
                        onClick={() => setPublishTarget(row)}>
                        {publish.isPending && publish.variables?.target === row ? "提交中…" : "发布"}
                      </button>
                    ) : null}
                    {allowed.includes("withdraw") ? (
                      <button type="button" className="btn sm" onClick={() => setWithdrawTarget(row)}>撤回</button>
                    ) : null}
                    {allowed.includes("close") ? (
                      <button type="button" className="btn sm" onClick={() => setCloseTarget(row)}>关闭</button>
                    ) : null}
                  </div>
                </li>
              );
            })}
          </ul>
        </RequestStateView>
      </Panel>

      {pendingPublication && <div className="section">
        <Panel title={<><h2>预检状态</h2>
          {latestPrecheck ? (
            <StatusBadge tone={latestPrecheck.status === "PASSED" ? "good"
              : latestPrecheck.status === "FAILED" ? "bad" : "blue"}>
              {latestPrecheck.status === "FAILED" || precheckTotal === 0
                ? PRECHECK_STATUS_LABEL[latestPrecheck.status]
                : `${precheckPassed} / ${precheckTotal} 通过`}
            </StatusBadge>
          ) : pendingPublication ? <span className="status warn">尚未预检</span> : <span className="status neutral">无待发布</span>}
        </>}>
          {latestPrecheck?.status === "FAILED" && <p>{precheckFailureMessage(latestPrecheck)}</p>}
          {precheckStages.length > 0 ? (
            precheckStages.map((stage, index) => {
              const ok = stage.status === "SUCCEEDED";
              const failed = stage.status === "FAILED";
              return (
                <div key={index} className="status-line" style={{
                  background: ok ? "var(--green-soft)" : failed ? "var(--red-soft)" : "var(--amber-soft)",
                  color: ok ? "var(--green)" : failed ? "var(--red)" : "var(--amber)",
                  marginBottom: 4,
                }}>
                  {ok ? "✓" : failed ? "×" : "!"}　{stage.message ?? "阶段执行中"}
                </div>
              );
            })
          ) : !latestPrecheck ? (
            <div className="state-block">
              <strong>{pendingPublication ? "尚未运行预检" : "暂无待预检发布"}</strong>
              <p>预检运行后这里将展示镜像治理、运行时健康与实验任务校验结果。</p>
            </div>
          ) : null}
        </Panel>
      </div>}

      {environmentsOpen && <LabEnvironments courseId={courseId} onClose={() => setEnvironmentsOpen(false)} />}
      <PublicationAudienceDialog courseId={courseId} open={Boolean(publishTarget)} busy={publish.isPending}
        onClose={() => setPublishTarget(null)} onConfirm={(enrollmentIds) => {
          if (publishTarget) publish.mutate({ target: publishTarget, enrollmentIds });
        }} />
      <ConfirmDialog open={withdrawTarget != null} onClose={() => setWithdrawTarget(null)}
        onConfirm={() => { if (withdrawTarget) withdraw.mutate(withdrawTarget); }}
        title="撤回实验？" eyebrow="实验发布" tone="danger" busy={withdraw.isPending}
        confirmLabel="确认撤回"
        description={<p>撤回后已分配任务的处理方式将按课程策略决定；撤回操作需要版本号匹配，若期间实验被他人修改会要求刷新。</p>}
      />
      <ConfirmDialog open={closeTarget != null} onClose={() => setCloseTarget(null)}
        onConfirm={() => { if (closeTarget) close.mutate(closeTarget); }}
        title="关闭实验？" eyebrow="实验发布" tone="danger" busy={close.isPending}
        confirmLabel="确认关闭"
        description={<p>关闭后不再接受新的提交；进行中的任务会按后端策略结束。</p>}
      />
    </>
  );
}

