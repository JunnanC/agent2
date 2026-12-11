/* From Uiverse.io by mobinkakei - https://uiverse.io/mobinkakei/grumpy-turtle-41
 * MIT License, Copyright (c) mobinkakei (Mobeen)
 */
import { useEffect, useId, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { agentApi, fileApi, studentApi } from "@edu/api-client";
import type { AgentFeedback, AgentMessage, AgentMode, AgentToolCall } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { ApiError } from "@edu/auth-client";
import { Button, EmptyState, Icon, Markdown, Panel, RequestStateView, useToast } from "@edu/ui";
import "./course-agent.css";

const toolStates: Record<string, string> = {
  PENDING_APPROVAL: "等待确认", QUEUED: "排队中", RUNNING: "执行中", SUCCEEDED: "已完成",
  FAILED: "执行失败", REJECTED: "已拒绝", DENIED: "禁止执行", EXPIRED: "已过期",
};
const noMessages: AgentMessage[] = [];

function researchHint(message: AgentMessage): string | null {
  const state = message.research_status ?? message.web_search;
  if (!state) return null;
  if (state.citation_status === "SUPPORTED" && state.relevance_status === "RELEVANT"
      && message.citation_status === "CITED"
      && message.web_sources?.some((source) => source.citations?.some((citation) => citation.supported))) {
    return state.read_status === "PARTIAL" ? "部分网页读取失败；已核对引用与成功读取的相关正文。"
      : "已读取网页资料并结合问题整理回答。";
  }
  if (state.search_status === "FAILED" || state.status === "FAILED") return "联网搜索服务暂时不可用，本次查询失败，请稍后重试。";
  if (state.read_status === "FAILED") return "未能读取网页正文；本次回答没有可核验的网页依据。";
  if (state.search_status === "NOT_ATTEMPTED" && state.read_status === "NOT_ATTEMPTED") return "尚未读取指定网页正文，本次回答未核实该网页。";
  if (state.status === "NO_RESULTS") return "搜索请求已完成，未返回结果。";
  if (state.relevance_status === "NO_RELEVANT_RESULTS") return "未找到与本次问题相关的正文依据；已读取的无关页面不能支持回答。";
  if (state.read_status === "SUCCEEDED" || state.read_status === "PARTIAL") return "已读取网页，但本次回答的引用尚未获得正文核验支持。";
  return "已找到搜索结果，但未能读取可核验正文；本次回答不把搜索摘要当作网页原文。";
}

// POST acknowledges a USER message; the ASSISTANT reply arrives asynchronously.
function agentReplyPending(messages: AgentMessage[]): boolean {
  const lastUserIndex = messages.findLastIndex((message) => message.role === "USER");
  return lastUserIndex >= 0 && !messages.slice(lastUserIndex + 1).some((message) =>
    message.role === "ASSISTANT" && ["COMPLETE", "FAILED"].includes(message.status));
}

export function CourseAgent({ courseId, taskId, placement = "floating" }: {
  courseId: string; taskId?: string; placement?: "floating" | "header";
}) {
  return <AgentLauncher title={taskId ? "实验助手" : "课程助手"} placement={placement}>
    <AgentConversation key={`${courseId}-${taskId ?? "course"}`} courseId={courseId} taskId={taskId} />
  </AgentLauncher>;
}

export function StudentAgent() {
  return <AgentLauncher title="学习助手"><EnrolledCourseAgent /></AgentLauncher>;
}

function AgentLauncher({ title, children, placement = "floating" }: {
  title: string; children: ReactNode; placement?: "floating" | "header";
}) {
  const [open, setOpen] = useState(false);
  const launcher = useRef<HTMLButtonElement>(null);
  const [panelHeight, setPanelHeight] = useState<number>();
  const panelId = useId();
  const label = open ? "关闭助手" : title;
  useEffect(() => {
    if (!open || placement !== "header") return;
    const resize = () => {
      const bottom = launcher.current?.getBoundingClientRect().bottom ?? 0;
      setPanelHeight(Math.max(0, window.innerHeight - bottom - 24));
    };
    resize();
    window.addEventListener("resize", resize);
    window.addEventListener("scroll", resize, true);
    return () => {
      window.removeEventListener("resize", resize);
      window.removeEventListener("scroll", resize, true);
    };
  }, [open, placement]);
  return <aside className={`course-agent-floating${placement === "header" ? " course-agent-header" : ""}`} aria-label={title}>
    <button ref={launcher} type="button" className="course-agent-launcher" aria-expanded={open} aria-controls={panelId}
      title={label} onClick={() => setOpen((value) => !value)}>
      <Icon name="bot" size={32} className="course-agent-launcher-icon" />
      <span className="course-agent-launcher-label">{label}</span>
    </button>
    <div id={panelId} hidden={!open} style={placement === "header" ? { maxHeight: panelHeight } : undefined}><Panel title={<h2>{title}</h2>}>
      {open && children}
    </Panel></div>
  </aside>;
}

function EnrolledCourseAgent() {
  const [courseId, setCourseId] = useState("");
  const enrollments = useQuery({ queryKey: keys.enrollments({ status: "ACTIVE" }),
    queryFn: () => studentApi.myEnrollments({ status: "ACTIVE", page_size: 100 }) });
  const courses = [...new Map((enrollments.data?.rows ?? []).filter((row) => row.status === "ACTIVE")
    .map((row) => [row.course_id, row])).values()];
  const selectedCourse = courses.find((course) => course.course_id === courseId);
  return <RequestStateView loading={enrollments.isLoading} error={enrollments.error} onRetry={() => void enrollments.refetch()}
    empty={!courses.length} emptyState={<EmptyState title="先加入课程，再使用学习助手" />}>
    {!selectedCourse && <label className="form-label">助手课程<select className="field" value=""
      onChange={(event) => setCourseId(event.target.value)}>
      <option value="">请选择课程</option>
      {courses.map((course) => <option key={course.course_id} value={course.course_id}>
        {course.course_title || "课程"}
      </option>)}
    </select></label>}
    {selectedCourse ? <><div className="agent-scope"><strong>{selectedCourse.course_title || "课程"}</strong>
      <button className="btn sm" type="button" onClick={() => setCourseId("")}>切换课程</button></div>
      <AgentConversation key={selectedCourse.course_id} courseId={selectedCourse.course_id} /></>
      : <p className="subtle">选择课程后，开始课程问答。</p>}
  </RequestStateView>;
}

function AgentConversation({ courseId, taskId }: { courseId: string; taskId?: string }) {
  const client = useQueryClient();
  const toast = useToast();
  const activeKey = keys.activeAgentSession(courseId, taskId);
  const [createdSessionId, setSessionId] = useState("");
  const [body, setBody] = useState("");
  const [feedbackSent, setFeedbackSent] = useState<Record<string, boolean>>({});
  const [assistantUnavailable, setAssistantUnavailable] = useState(false);
  const mounted = useRef(false);
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  const profile = useQuery({ queryKey: keys.agentProfile(courseId), queryFn: () => agentApi.courseProfile(courseId) });
  // A valid enrollment may have no assistant profile. Keep the unavailable
  // state local to this panel so the surrounding student page remains usable.
  const configuredProfile = profile.data?.profile ?? null;
  const modes = (configuredProfile ? profile.data?.capabilities?.modes ?? [] : [])
    .filter(mode => taskId || mode === "KNOWLEDGE_QA");
  const selectedMode: AgentMode | undefined = modes.includes("KNOWLEDGE_QA") ? "KNOWLEDGE_QA" : modes[0];
  const restoreKey = ["agent-session-restore", courseId, taskId, configuredProfile?.public_id, selectedMode];
  const restored = useQuery({
    queryKey: restoreKey,
    queryFn: () => agentApi.findSession(courseId, selectedMode!, taskId),
    enabled: Boolean(selectedMode && configuredProfile), retry: false,
  });
  const sessionId = createdSessionId || restored.data?.public_id || "";
  const session = useQuery({ queryKey: keys.agentSession(sessionId), queryFn: () => agentApi.session(sessionId), enabled: Boolean(sessionId) });
  const messages = useQuery({ queryKey: keys.agentMessages(sessionId), queryFn: () => agentApi.messages(sessionId), enabled: Boolean(sessionId),
    refetchInterval: (query) => {
      const rows = query.state.data?.rows ?? [];
      return agentReplyPending(rows) || rows.some((message) => message.tool_calls.some((tool) => ["QUEUED", "RUNNING"].includes(tool.state?.status ?? ""))) ? 2000 : false;
    },
  });
  const send = useMutation({
    mutationFn: async () => {
      if (restored.isPending || restored.isError) throw new Error("请先恢复课程对话后重试");
      let id = sessionId;
      if (!id) {
        if (!selectedMode) throw new Error("当前课程尚未开放助手");
        const data = await (taskId ? agentApi.createTaskSession(taskId, selectedMode) : agentApi.createCourseSession(courseId, selectedMode));
        if (!mounted.current) return null;
        if (!data?.public_id) throw new Error("学习助手暂不可用");
        id = data.public_id;
        client.setQueryData(keys.agentSession(id), data); client.setQueryData(activeKey, id);
        setSessionId(id);
      }
      return { message: await agentApi.sendMessage(id, body.trim()), id };
    },
    onSuccess: (result) => {
      if (!mounted.current || !result) return;
      const { message, id } = result;
      client.setQueryData(keys.agentMessages(id), (previous: Awaited<ReturnType<typeof agentApi.messages>> | undefined) => {
        const rows = [...(previous?.rows ?? []).filter((item) => item.public_id !== message.public_id), message];
        return { rows, page: 1, pageSize: rows.length, total: rows.length };
      });
      setBody(""); void client.invalidateQueries({ queryKey: keys.agentMessages(id) });
    }, onError: (error) => {
      if (!mounted.current) return;
      if (error instanceof ApiError && error.kind === "auth") { setLoginEnded(true); return; }
      setAssistantUnavailable(true);
      toast.notify("当前课程暂时无法使用学习助手，请稍后重试。", "error");
    },
  });
  const feedback = useMutation({ mutationFn: (input: { id: string; rating: AgentFeedback["rating"] }) => agentApi.feedback(input.id, { rating: input.rating }),
    onSuccess: (_, input) => { setFeedbackSent((current) => ({ ...current, [input.id]: true })); toast.notify("反馈已提交"); },
    onError: (error) => toast.notify(error.message, "error"),
  });
  const decide = useMutation({ mutationFn: (input: { tool: AgentToolCall; decision: "APPROVED" | "REJECTED" }) => {
    if (input.tool.state?.status !== "PENDING_APPROVAL") throw new Error("工具调用状态已变化，请刷新后重试");
    return agentApi.decideToolCall(input.tool.public_id, { decision: input.decision }, input.tool.state.row_version);
  }, onSuccess: () => { void messages.refetch(); }, onError: (error) => { toast.notify(error.message, "error"); void messages.refetch(); } });
  const download = useMutation({ mutationFn: (assetId: string) => fileApi.createDownloadGrant(assetId),
    onSuccess: (grant) => { if (grant.download_path.startsWith("/files/") && !grant.download_path.includes("\\")) window.location.assign(grant.download_path); else toast.notify("下载地址无效", "error"); },
    onError: (error) => toast.notify(error.message, "error"),
  });
  const rows = messages.data?.rows ?? noMessages;
  const waiting = agentReplyPending(rows);
  const pendingId = waiting ? rows.findLast((message) => message.role === "USER")?.public_id : undefined;
  const [streamed, setStreamed] = useState({ id: "", body: "" });
  const [loginEnded, setLoginEnded] = useState(false);
  const refetchSession = session.refetch;
  const log = useRef<HTMLDivElement>(null);
  const followLatest = useRef(true);
  useEffect(() => {
    if (!sessionId || !pendingId || typeof EventSource === "undefined") return;
    let active = true;
    const source = new EventSource(`/api/v2/agent-sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(pendingId)}/stream`);
    source.addEventListener("snapshot", (event) => {
      if (!active) return;
      try {
        const value = JSON.parse((event as MessageEvent).data) as { body: unknown };
        if (typeof value.body === "string") setStreamed({ id: pendingId, body: value.body });
      } catch { /* The persisted message remains available through polling. */ }
    });
    source.addEventListener("session-ended", () => {
      if (!active) return;
      active = false;
      source.close();
      setStreamed({ id: "", body: "" });
      setLoginEnded(true);
      client.removeQueries({ queryKey: keys.agentMessages(sessionId) });
      // This authorized request uses the normal 401 hook to clear all account
      // caches and return to login; no synthetic expiry or shared cache clearing.
      void refetchSession();
    });
    source.addEventListener("done", () => { active = false; source.close(); void client.invalidateQueries({ queryKey: keys.agentMessages(sessionId) }); });
    source.onerror = () => { active = false; source.close(); };
    return () => { active = false; source.close(); };
  }, [sessionId, pendingId, client, refetchSession]);
  const liveBody = pendingId === streamed.id ? streamed.body : "";
  useEffect(() => {
    if (log.current && followLatest.current) log.current.scrollTop = log.current.scrollHeight;
  }, [rows, liveBody]);
  if (loginEnded || [profile.error, session.error, messages.error].some(error =>
    error instanceof ApiError && error.kind === "auth")) {
    return <p role="status">登录已失效，请重新登录。</p>;
  }
  if (assistantUnavailable || (session.error && !(session.error instanceof ApiError && session.error.kind === "auth"))) {
    return <div>
      <p role="status">当前课程暂时无法使用学习助手，请稍后重试。</p>
      <Button onClick={() => { setAssistantUnavailable(false); void profile.refetch(); if (sessionId) void session.refetch(); }}>重新检查开放状态</Button>
    </div>;
  }
  if (profile.error instanceof ApiError && profile.error.status === 404) return <div>
    <p role="status">当前课程尚未开放实验助手，请联系教师在课程页“开发助手”中开启。</p>
    <Button onClick={() => void profile.refetch()}>重新检查开放状态</Button>
  </div>;
  if (profile.error) return <div>
    <p role="status">当前课程暂时无法使用学习助手，请稍后重试。</p>
    <Button onClick={() => void profile.refetch()}>重新检查开放状态</Button>
  </div>;
  if (restored.isError) return <div>
    <p role="status">当前课程暂时无法使用学习助手，请稍后重试。</p>
    <Button onClick={() => void restored.refetch()}>重试</Button>
  </div>;
  if (sessionId && configuredProfile && session.data && session.data.profile_id !== configuredProfile.public_id) return <div>
    <p role="status">教师已更新助手配置，请开始新对话继续提问。</p>
    <Button onClick={() => { client.removeQueries({ queryKey: activeKey, exact: true }); client.setQueryData(restoreKey, null); setSessionId(""); }}>开始新对话</Button>
  </div>;
  return <RequestStateView loading={profile.isLoading} error={profile.error} onRetry={() => void profile.refetch()} empty={!modes.length} emptyState={<EmptyState title="该课程暂未配置学习助手" hint="你可以继续使用课程和任务等功能。" />}>
    <div className="agent-conversation">
    {sessionId && <>
      <RequestStateView loading={session.isLoading} error={session.error} empty={false} onRetry={() => void session.refetch()}>
        {session.data && session.data.status !== "ACTIVE" && <p role="status">当前对话已暂停，请稍后重试或联系教师。</p>}
      </RequestStateView>
      <RequestStateView loading={messages.isLoading} error={messages.error} onRetry={() => void messages.refetch()} empty={!rows.length} emptyState={<p className="subtle">输入你的课程或实验问题。</p>}>
        <div ref={log} className="agent-messages" role="log" aria-label="助手对话" onScroll={() => {
          const el = log.current; if (el) followLatest.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}>{rows.filter((message) => ["USER", "ASSISTANT"].includes(message.role)).map((message) => <article className={`agent-message ${message.role === "USER" ? "agent-message-user" : "agent-message-assistant"}`} key={message.public_id}>
          <span className="agent-message-role">{message.role === "USER" ? "我" : "助手"}</span>
          {message.role === "USER" ? <p className="agent-user-text">{message.body}</p> : <Markdown source={assistantText(message.body)} />}
          {message.status === "FAILED" && <p role="alert">回复生成失败，可重新提问。</p>}
          {message.citations.length > 0 && <details className="agent-citations"><summary>课程资料来源（{message.citations.length}）</summary>{message.citations.map((citation, index) => <div className="item" key={citation.public_id}><div><strong>[{index + 1}] {citation.title}</strong><p>{citation.accessible ? citation.snippet : "引用内容暂不可访问"}</p></div>
            {citation.accessible && citation.asset_id && <Button size="sm" disabled={download.isPending} onClick={() => download.mutate(citation.asset_id!)}>下载引用</Button>}</div>)}</details>}
          {researchHint(message) && <p className="subtle">{researchHint(message)}</p>}
          {!!message.web_sources?.length && <details className="agent-citations">
            <summary>网页资料来源（{message.web_sources.length}）</summary>
            {message.web_sources.map((source, index) => <div className="item" key={`${message.public_id}-web-${index}`}><div>
              <strong>{source.reference != null && `[${source.reference}] `}{/^https?:\/\//.test(source.url)
                ? <a href={source.url} target="_blank" rel="noopener noreferrer">{source.title}</a> : source.title}</strong>
              <p>{source.snippet}</p>
              {source.citations?.filter((citation) => citation.supported).map((citation, i) => <blockquote key={i}>{citation.quote}</blockquote>)}
            </div></div>)}
          </details>}
          {message.tool_calls.map((tool) => <div className="section" key={tool.public_id}>
            <strong>{tool.tool_name}</strong><span> · {toolStates[tool.state?.status ?? ""] ?? tool.state?.status}</span>
            {tool.state?.status === "PENDING_APPROVAL" && <div className="page-actions"><span>该操作需要你确认（{tool.risk}）</span>
              <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate({ tool, decision: "APPROVED" })}>允许执行</Button>
              <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate({ tool, decision: "REJECTED" })}>拒绝执行</Button></div>}
            {tool.state?.error_code && <p role="alert">工具执行失败：{tool.state.error_code}</p>}
          </div>)}
          {message.role === "ASSISTANT" && message.status === "COMPLETE" && <div className="page-actions">
            <Button size="sm" disabled={feedback.isPending || feedbackSent[message.public_id]} onClick={() => feedback.mutate({ id: message.public_id, rating: "USEFUL" })}>有帮助</Button>
            <Button size="sm" disabled={feedback.isPending || feedbackSent[message.public_id]} onClick={() => feedback.mutate({ id: message.public_id, rating: "NOT_USEFUL" })}>没有帮助</Button>
          </div>}
        </article>)}{waiting && <article className="agent-message agent-message-assistant agent-streaming" aria-label="助手正在回复">
          <span className="agent-message-role">助手</span><Markdown source={assistantText(liveBody)} />
          {!liveBody && <span className="subtle agent-thinking-status" role="status">正在思考<span className="agent-thinking-loader" aria-hidden="true">
            <span className="agent-thinking-loader-dot" />
            <span className="agent-thinking-loader-dot agent-thinking-loader-dot--middle" />
            <span className="agent-thinking-loader-dot agent-thinking-loader-dot--end" />
            <span className="agent-thinking-loader-shadow" />
            <span className="agent-thinking-loader-shadow agent-thinking-loader-shadow--middle" />
            <span className="agent-thinking-loader-shadow agent-thinking-loader-shadow--end" />
          </span></span>}
        </article>}</div>
      </RequestStateView>
    </>}
      <form className="agent-composer" onSubmit={(event) => { event.preventDefault(); if (body.trim() && !waiting && !send.isPending && (!sessionId || session.data?.status === "ACTIVE")) send.mutate(); }}>
        <label className="form-label" htmlFor={`agent-body-${taskId ?? courseId}`}>向助手提问</label>
        <textarea className="field" id={`agent-body-${taskId ?? courseId}`} rows={3} value={body} disabled={send.isPending} onChange={(event) => setBody(event.target.value)} />
        <RequestStateView loading={restored.isLoading} error={restored.error} empty={false} onRetry={() => void restored.refetch()} />
        <Button type="submit" variant="primary" disabled={!body.trim() || send.isPending || waiting || restored.isPending || restored.isError || messages.isError || Boolean(sessionId && session.data?.status !== "ACTIVE")}>{send.isPending ? "发送中…" : "发送"}</Button>
      </form>
    </div>
  </RequestStateView>;
}

function assistantText(value: string): string {
  if (/DSML|<\s*\/?\s*(?:function_calls|tool_calls?|invoke|parameter)\b|\[\s*TOOL_CALLS\s*\]/i.test(value)) {
    return "本次回答未能正常生成，请重试。";
  }
  return value.replace(/<think>[\s\S]*?(?:<\/think>|$)/gi, "")
    .replace(/^(?:#{1,6}\s*|\*\*)?(?:导读|阅读导引|内容导读)(?:\*\*)?[^\n]*\n?[\s\S]*?(?=\n\n|\n#{1,6}\s|$)/gm, "").trim();
}
