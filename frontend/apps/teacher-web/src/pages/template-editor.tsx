import { useRef, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useParams } from "react-router-dom";
import { labAssessmentApi, teachingApi, type TemplateVersion } from "@edu/api-client";
import { newIdempotencyKey } from "@edu/auth-client";
import { keys } from "@edu/query-keys";
import { Panel, RequestStateView, useToast } from "@edu/ui";
import { AssessmentQuestions } from "@/components/assessment-questions";
import { LabEnvironments } from "@/components/lab-environments";
import { RubricCreate } from "@/components/rubric-create";
import { PublicationAudienceDialog } from "@/components/publication-audience-dialog";
import { TEMPLATE_VERSION_STATUS_LABEL, apiErrorMessage } from "@/lib/format";
import { precheckFailureMessage } from "@/lib/precheck-errors";

export function TemplateEditor() {
  const { courseId = "", templateId = "" } = useParams();
  const base = `/courses/${courseId}`;
  const toast = useToast();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [selected, setSelected] = useState("");
  const [environmentsOpen, setEnvironmentsOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [error, setError] = useState("");
  const [start, setStart] = useState(() => {
    const now = new Date();
    return new Date(now.getTime() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
  });
  const [end, setEnd] = useState("");
  const [reportOptions, setReportOptions] = useState(false);
  const [reportRequired, setReportRequired] = useState(false);
  const [rubricVersionId, setRubricVersionId] = useState("");
  const [audienceOpen, setAudienceOpen] = useState(false);
  const publishRequest = useRef<{ payload: string; key: string } | null>(null);
  const templateQuery = useQuery({ queryKey: ["teaching-template", courseId, templateId], queryFn: () => teachingApi.template(courseId, templateId) });
  const template = templateQuery.data;
  const rubrics = useQuery({ queryKey: keys.rubrics(courseId), queryFn: () => teachingApi.rubrics(courseId), enabled: reportOptions });
  const versions = useQuery({ queryKey: keys.templateVersions(courseId, templateId),
    queryFn: () => teachingApi.templateVersions(courseId, templateId),
    refetchInterval: (query) => query.state.data?.rows.some((item) => item.status === "PRECHECKING") ? 2000 : false });
  const version = versions.data?.rows.find((item) => item.public_id === selected) ?? versions.data?.rows[0];
  const environments = useQuery({ queryKey: ["lab-environments", courseId], queryFn: () => labAssessmentApi.environments(courseId) });
  const questions = version?.chapters?.flatMap((chapter) => chapter.tasks) ?? [];
  const hasProgramming = questions.some((question) => question.task_type === "PROGRAMMING");
  const readOnly = version?.status === "PUBLISHED" || version?.status === "WITHDRAWN";
  const locked = !version || readOnly || busy || version.status === "PRECHECKING";

  async function update(operation: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try { await operation(); }
    catch (cause) { setError(cause instanceof Error && !("payload" in cause) ? cause.message : apiErrorMessage(cause)); }
    finally { await versions.refetch(); setBusy(false); }
  }

  async function publish(event: FormEvent, target: TemplateVersion) {
    event.preventDefault();
    if (!template || busy) return;
    if (new Date(end) <= new Date(start)) { setError("截止时间必须晚于开放时间。"); return; }
    if (hasProgramming && reportRequired && !target.report_template_asset_id && !rubricVersionId) {
      setError("请为实验报告选择评分表。");
      return;
    }
    setError("");
    setAudienceOpen(true);
  }

  async function confirmPublish(selectedEnrollmentIds: string[]) {
    if (!template || !version || busy) return;
    setAudienceOpen(false);
    setPublishing(true);
    try {
      await update(async () => {
        const settled = ["PUBLISHED", "PRECHECK_PASSED"];
        let current = version;
        if (!settled.includes(version.status)) {
          if (version.status !== "PRECHECKING") await teachingApi.precheck(courseId, version.public_id, version.row_version);
          for (let attempt = 0; attempt < 30; attempt++) {
            await new Promise((resolve) => setTimeout(resolve, 1500));
            current = await teachingApi.templateVersion(courseId, version.public_id);
            if (current.status !== "PRECHECKING") break;
          }
          if (current.status === "PRECHECK_FAILED") {
            const latest = (await teachingApi.precheckRuns(courseId, current.public_id)).rows[0];
            throw new Error(latest ? precheckFailureMessage(latest) : "实验预检未通过，请检查环境和题目。");
          }
          if (!settled.includes(current.status)) throw new Error("预检仍在运行，稍后可再次点击发布实验。");
        }
        const payload = {
          template_version_id: current.public_id,
          template_row_version: Number(current.row_version),
          publish_now: true,
          title: template.name,
          description: template.description ?? "",
          audience_mode: "SELECTED",
          selected_enrollment_ids: selectedEnrollmentIds,
          window_start: new Date(start).toISOString(),
          window_end: new Date(end).toISOString(),
          report_required: hasProgramming && reportRequired,
          rubric_version_id: hasProgramming && reportRequired && rubricVersionId ? rubricVersionId : null,
          review_mode: "MANUAL",
        };
        const serialized = JSON.stringify(payload);
        if (publishRequest.current?.payload !== serialized) publishRequest.current = { payload: serialized, key: newIdempotencyKey() };
        const publication = await teachingApi.createPublication(courseId, payload, publishRequest.current.key);
        await Promise.all([
          client.invalidateQueries({ queryKey: keys.publications(courseId) }),
          client.invalidateQueries({ queryKey: keys.templates(courseId, {}) }),
          client.invalidateQueries({ queryKey: ["teaching-courses", "overview-summary"] }),
        ]);
        toast.notify(publication.status === "PUBLISHING" ? "实验正在发布并分配给学生" : "实验已发布");
        navigate(`${base}/publishing`);
      });
    } finally { setPublishing(false); }
  }

  return <div className="template-workspace">
    <header className="template-workspace-heading">
      <Link className="back" to={`${base}/templates`}>‹ 返回实验模板</Link>
      <h2>{template?.name ?? "实验模板"}</h2>
      {version && <div className="template-version-controls">
        <label>版本<select className="field" disabled={busy} value={version.public_id} onChange={(event) => { setSelected(event.target.value); setError(""); }}>
          {versions.data?.rows.map((item) => <option key={item.public_id} value={item.public_id}>第 {item.version_no} 版 · {TEMPLATE_VERSION_STATUS_LABEL[item.status] ?? item.status}</option>)}
        </select></label>
        {readOnly && <button className="btn" disabled={busy} onClick={() => void update(async () => {
          const draft = await teachingApi.cloneTemplateVersion(courseId, version.public_id, version.row_version);
          setSelected(draft.public_id);
        })}>复制为新草稿</button>}
      </div>}
    </header>
    <RequestStateView loading={versions.isLoading || templateQuery.isLoading} error={versions.error ?? templateQuery.error} empty={false}
      onRetry={() => { void versions.refetch(); void templateQuery.refetch(); }} />
    {!version && versions.isSuccess && <button className="btn" disabled={busy} onClick={() => void update(async () => {
      const draft = await teachingApi.createTemplateVersion(courseId, templateId, {});
      setSelected(draft.public_id);
    })}>创建草稿版本</button>}
    {version && <>
      <Panel title={<h3>实验环境</h3>} actions={<button type="button" className="btn" disabled={busy} onClick={() => setEnvironmentsOpen(true)}>管理课程环境</button>}>
        <label className="template-environment">运行环境<select className="field" disabled={locked || environments.isPending || environments.isError}
          value={version.environment_snapshot?.environment_id ?? ""}
          onChange={(event) => { const id = event.target.value; void update(() => teachingApi.updateTemplateVersion(courseId, version.public_id, { environment_id: id }, version.row_version)); }}>
          <option value="" disabled>{version.resource_profile_id ? "已有运行配置，可选择课程环境替换" : "请选择课程环境"}</option>
          {environments.data?.rows.map((environment) => <option key={environment.public_id} value={environment.public_id}>{environment.display_name}</option>)}
        </select></label>
        {version.environment_snapshot?.name && <p className="subtle">已保存环境规格 · {version.environment_snapshot.memory_mb} MiB</p>}
        {!version.environment_snapshot?.environment_id && !version.resource_profile_id && <p className="subtle">编程题需要选择运行环境。纯选择题可直接发布。</p>}
        {environments.isError && <p role="alert">无法加载课程环境。<button type="button" className="btn sm" onClick={() => void environments.refetch()}>重试</button></p>}
      </Panel>
      <Panel>
        <AssessmentQuestions key={version.public_id} courseId={courseId} templateId={templateId} version={version} refresh={versions.refetch} disabled={busy} />
      </Panel>
      {version.status !== "WITHDRAWN" && <Panel title={<h3>发布实验</h3>}>
        <form className="template-publish-form" onSubmit={(event) => void publish(event, version)}>
          <p className="subtle">发布给本教学班的在读学生。</p>
          <div className="template-publish-times">
            <label>开放时间<input type="datetime-local" className="field" required value={start} onChange={(event) => setStart(event.target.value)} disabled={busy} /></label>
            <label>截止时间<input type="datetime-local" className="field" required value={end} onChange={(event) => setEnd(event.target.value)} disabled={busy} /></label>
          </div>
          {hasProgramming && <details onToggle={(event) => setReportOptions(event.currentTarget.open)}>
            <summary>实验报告（可选）</summary>
            <label><input type="checkbox" checked={reportRequired} disabled={busy} onChange={(event) => setReportRequired(event.target.checked)} /> 要求提交报告</label>
            {reportRequired && <>
              <label>评分表<select className="field" value={rubricVersionId} disabled={busy} onChange={(event) => setRubricVersionId(event.target.value)}>
                <option value="">{version.report_template_asset_id ? "使用模板自带的报告文件" : "请选择已发布的评分表"}</option>
                {rubrics.data?.rows.filter((item) => item.current_version_id && item.status === "PUBLISHED").map((item) => <option key={item.public_id} value={item.current_version_id!}>{item.name}</option>)}
              </select></label>
              {reportOptions && !busy && <RubricCreate courseId={courseId} onCreated={() => void rubrics.refetch()} />}
            </>}
          </details>}
          <button className="btn primary" disabled={!template || busy || !questions.length || (hasProgramming && !version.environment_snapshot?.environment_id && !version.resource_profile_id)}>{publishing ? "正在预检并发布…" : "发布实验"}</button>
          {error && <p className="template-workspace-error" role="alert">{error}</p>}
        </form>
      </Panel>}
    </>}
    <PublicationAudienceDialog courseId={courseId} open={audienceOpen} busy={publishing}
      onClose={() => setAudienceOpen(false)} onConfirm={(ids) => void confirmPublish(ids)} />
    {error && (!version || version.status === "WITHDRAWN") && <p className="template-workspace-error" role="alert">{error}</p>}
    {environmentsOpen && <LabEnvironments courseId={courseId} onClose={() => setEnvironmentsOpen(false)} />}
  </div>;
}
