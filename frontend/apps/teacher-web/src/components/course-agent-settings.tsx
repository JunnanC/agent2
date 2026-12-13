import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { teachingAgentApi, type AgentMode } from "@edu/api-client";
import { newIdempotencyKey } from "@edu/auth-client";
import { Button } from "@edu/ui";
import { apiErrorMessage } from "@/lib/format";

const modes: Array<[AgentMode, string]> = [
  ["KNOWLEDGE_QA", "课程问答"], ["SOCRATIC_HINT", "实验提示"],
  ["DEBUG_ASSIST", "调试指导"], ["CODE_ASSIST", "代码辅助"], ["REPORT_COACH", "报告指导"],
];
const statusText = { DRAFT: "待检查", EVALUATING: "检查中", ACTIVE: "已开放", RETIRED: "已停用" };

export function CourseAgentSettings({ courseId }: { courseId: string }) {
  const client = useQueryClient();
  const queryKey = ["teaching-agent-profiles", courseId];
  const profiles = useQuery({ queryKey, queryFn: () => teachingAgentApi.profiles(courseId),
    refetchInterval: query => query.state.data?.some(item => item.status === "EVALUATING") ? 2000 : false });
  const options = useQuery({ queryKey: ["teaching-agent-options", courseId], queryFn: () => teachingAgentApi.options(courseId) });
  const [route, setRoute] = useState("");
  const [selected, setSelected] = useState<AgentMode[]>(modes.map(([mode]) => mode));
  const [runs, setRuns] = useState<Record<string, string[]>>({});
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const retry = useRef<{ command: string; key: string } | null>(null);
  const keyFor = (command: string) => {
    if (retry.current?.command !== command) retry.current = { command, key: newIdempotencyKey() };
    return retry.current.key;
  };
  const modelNames = new Set<string>();
  const available = (options.data?.model_routes ?? []).filter(item => {
    if (!["OPENAI_COMPATIBLE", "OPENAI", "DEEPSEEK"].includes(item.provider)) return false;
    const name = item.model_name.trim().toLowerCase();
    if (modelNames.has(name)) return false;
    modelNames.add(name);
    return true;
  });
  const selectedRoute = route || available[0]?.public_id || "";
  const active = profiles.data?.find(item => item.status === "ACTIVE");
  const candidate = profiles.data?.find(item => ["DRAFT", "EVALUATING"].includes(item.status));
  const runIds = candidate ? runs[candidate.public_id] ?? candidate.evaluation_run_ids ?? (candidate.last_eval_run_id ? [candidate.last_eval_run_id] : []) : [];
  const evaluations = useQuery({ queryKey: ["teaching-agent-evaluations", courseId, candidate?.public_id, runIds],
    queryFn: () => Promise.all(runIds.map(id => teachingAgentApi.evaluation(courseId, id))),
    enabled: runIds.length > 0,
    refetchInterval: query => query.state.data?.some(run => ["QUEUED", "PENDING", "RUNNING"].includes(run.status)) ? 2000 : false });
  const checked = Boolean(evaluations.data?.length && evaluations.data.every(run => run.status === "PASSED" && run.passed));
  const failed = evaluations.data?.some(run => run.status === "FAILED");
  const mutate = useMutation({
    mutationFn: async (command: "create" | "evaluate" | "activate" | "retire") => {
      setError(""); setNotice("");
      if (command === "create") {
        await teachingAgentApi.create(courseId, { modes: selected, model_route: selectedRoute }, keyFor(JSON.stringify({ command, selected, selectedRoute })));
        setNotice("配置已保存，请提交检查。");
      } else if (command === "evaluate" && candidate) {
        const result = await teachingAgentApi.evaluate(courseId, candidate, keyFor(`evaluate:${candidate.public_id}:${candidate.row_version}`));
        setRuns(current => ({ ...current, [candidate.public_id]: result.eval_runs.map(run => run.public_id) }));
        setNotice("检查已提交，通过后可开启学生助手。");
      } else if (command === "activate" && candidate) {
        await teachingAgentApi.action(courseId, candidate, "activate", keyFor(`activate:${candidate.public_id}:${candidate.row_version}`));
        setNotice("学生实验 AI 助手已开放。");
      } else if (command === "retire" && active) {
        await teachingAgentApi.action(courseId, active, "retire", keyFor(`retire:${active.public_id}:${active.row_version}`));
        setNotice("学生助手已停用。");
      }
    },
    onSuccess: async () => { retry.current = null; await client.invalidateQueries({ queryKey }); },
    onError: reason => { setError(apiErrorMessage(reason)); void profiles.refetch(); },
  });

  if (profiles.isPending || options.isPending) return <p role="status">正在读取助手配置…</p>;
  if (profiles.isError || options.isError) return <div><p role="alert">无法读取开发助手配置。</p><Button onClick={() => { void profiles.refetch(); void options.refetch(); }}>重新读取</Button></div>;
  return <div className="rail">
    <section className="panel">
      <h3>学生实验 AI 助手</h3>
      <p role="status">{active ? `已开放 · 配置版本 ${active.version_no}` : "尚未开放"}</p>
      <p className="subtle">开启后，已入班学生可以在课程和实验答题页面提问。新配置检查通过后再开启。</p>
      {active && <><p>辅助范围：{modes.filter(([mode]) => active.modes.includes(mode)).map(([, label]) => label).join("、")}</p>
        <Button disabled={mutate.isPending} onClick={() => mutate.mutate("retire")}>停用学生助手</Button></>}
    </section>
    {candidate && <section className="panel">
      <h3>配置版本 {candidate.version_no} · {statusText[candidate.status]}</h3>
      <p>{modes.filter(([mode]) => candidate.modes.includes(mode)).map(([, label]) => label).join("、")}</p>
      {candidate.status === "DRAFT" ? <Button disabled={mutate.isPending} onClick={() => mutate.mutate("evaluate")}>检查配置</Button> : <>
        <p role="status">{failed ? "检查未通过，请创建新配置。" : checked ? "检查已通过，可以开启。" : "正在检查配置，可稍后重新读取结果。"}</p>
        {evaluations.isError && <p role="alert">检查结果读取失败，请重新读取。</p>}
        <div className="page-actions"><Button disabled={!checked || mutate.isPending} onClick={() => mutate.mutate("activate")}>开启学生助手</Button>
          <Button disabled={mutate.isPending} onClick={() => { void profiles.refetch(); void evaluations.refetch(); }}>重新读取结果</Button></div>
      </>}
    </section>}
    {(!candidate || failed) && <section className="panel">
      <h3>{active ? "创建新配置" : "配置学生助手"}</h3>
      {!available.length ? <p role="status">暂无可用 AI 模型，请联系管理员配置 AI 服务或启用模型路由。</p> : <>
        <label className="form-label">AI 模型<select className="field" value={selectedRoute} disabled={mutate.isPending}
          onChange={event => setRoute(event.target.value)}>{available.map(item => <option key={item.public_id} value={item.public_id}>{item.model_name}</option>)}</select></label>
        <fieldset><legend>允许的辅助范围</legend>{modes.map(([mode, label]) => <label key={mode} style={{ display: "block", margin: "10px 0" }}>
          <input type="checkbox" checked={selected.includes(mode)} disabled={mutate.isPending} onChange={event => setSelected(current => event.target.checked ? [...current, mode] : current.filter(value => value !== mode))} /> {label}</label>)}</fieldset>
        <Button disabled={mutate.isPending || !selected.length || !selectedRoute} onClick={() => mutate.mutate("create")}>{mutate.isPending ? "正在保存…" : "保存助手配置"}</Button>
      </>}
    </section>}
    {error && <p role="alert">{error}</p>}{notice && <p role="status">{notice}</p>}
  </div>;
}
