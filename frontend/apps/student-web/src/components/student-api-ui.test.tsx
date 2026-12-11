import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { agentApi, meApi, studentApi } from "@edu/api-client";
import type { AgentMessage, Enrollment } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { keys } from "@edu/query-keys";
import { ApiError } from "@edu/auth-client";
import { EnrollmentExit } from "./enrollment-exit";
import { LearningHistory } from "./learning-history";
import { CourseAgent, StudentAgent } from "./course-agent";
import type { ReactNode } from "react";
import directResearch from "./__fixtures__/r10-direct-research.json";

vi.mock("@edu/api-client", () => ({
  studentApi: { enrollment: vi.fn(), myEnrollments: vi.fn(), dropCheck: vi.fn(), dropEnrollment: vi.fn(), withdrawEnrollment: vi.fn() },
  meApi: { learningHistory: vi.fn() },
  agentApi: { findSession: vi.fn(), courseProfile: vi.fn(), createCourseSession: vi.fn(), createTaskSession: vi.fn(), session: vi.fn(), messages: vi.fn(), sendMessage: vi.fn(), feedback: vi.fn(), decideToolCall: vi.fn() },
  fileApi: { createDownloadGrant: vi.fn() },
}));

const enrollment = { public_id: "en-1", course_id: "course-1", course_title: "编程基础", status: "ACTIVE", row_version: "1" } as Enrollment;
const list = <T,>(rows: T[]) => ({ rows, page: 1, pageSize: 20, total: rows.length });
const message = (id: string, role: string, body: string): AgentMessage => ({ public_id: id, role, body, status: "COMPLETE", created_at: "2026-11-03T00:00:00Z", citations: [], tool_calls: [] });
const clients: QueryClient[] = [];
function show(content: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  clients.push(client);
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter>{content}</MemoryRouter></ToastProvider></QueryClientProvider>);
  return client;
}
beforeEach(() => { vi.resetAllMocks(); vi.mocked(agentApi.findSession).mockResolvedValue(null); });
afterEach(() => { cleanup(); clients.splice(0).forEach((client) => client.clear()); vi.unstubAllGlobals(); });

describe("学生课程接口入口", () => {
  it("显示退出阻塞原因并禁止提交", async () => {
    vi.mocked(studentApi.enrollment).mockResolvedValue(enrollment);
    vi.mocked(studentApi.dropCheck).mockResolvedValue({ allowed: false, blockers: [{ type: "runtime", count: 1, refs: ["task-1"], message: "请先停止运行中的实验" }] });
    show(<EnrollmentExit enrollment={enrollment} />);
    fireEvent.click(screen.getByRole("button", { name: "退出课程" }));
    expect(await screen.findByText(/请先停止运行中的实验/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("退出原因"), { target: { value: "选课调整" } });
    expect(screen.getByRole("button", { name: "确认退出" })).toBeDisabled();
    expect(studentApi.dropEnrollment).not.toHaveBeenCalled();
  });

  it("说明有未完成任务也可退出，使用最新选课版本提交并刷新待办", async () => {
    vi.mocked(studentApi.enrollment).mockResolvedValue({ ...enrollment, row_version: "9" });
    vi.mocked(studentApi.dropCheck).mockResolvedValue({ allowed: true, blockers: [] });
    vi.mocked(studentApi.dropEnrollment).mockResolvedValue({ ...enrollment, status: "DROPPED" });
    const client = show(<EnrollmentExit enrollment={enrollment} />);
    const invalidate = vi.spyOn(client, "invalidateQueries");
    fireEvent.click(screen.getByRole("button", { name: "退出课程" }));
    await screen.findByLabelText("退出原因");
    expect(screen.getByText(/有未完成任务也可以退出课程/)).toBeInTheDocument();
    expect(screen.getByText(/退课立即生效.*通知课程老师.*无需老师同意/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("退出原因"), { target: { value: "  选课调整  " } });
    await waitFor(() => expect(screen.getByRole("button", { name: "确认退出" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "确认退出" }));
    await waitFor(() => expect(studentApi.dropEnrollment).toHaveBeenCalledWith("en-1", { reason: "选课调整" }, "9"));
    await waitFor(() => expect(invalidate).toHaveBeenCalledWith({ queryKey: ["student"] }));
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ["tasks"] });
    expect(await screen.findByText("已退出课程")).toBeInTheDocument();
  });

  it("待审核申请走撤回接口，不执行退课检查", async () => {
    const pending = { ...enrollment, status: "PENDING" as const, row_version: "3" };
    vi.mocked(studentApi.enrollment).mockResolvedValue(pending);
    vi.mocked(studentApi.withdrawEnrollment).mockResolvedValue({ ...pending, status: "WITHDRAWN" });
    show(<EnrollmentExit enrollment={pending} />);
    fireEvent.click(screen.getByRole("button", { name: "撤回申请" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "确认撤回" })).toBeEnabled());
    fireEvent.click(screen.getByRole("button", { name: "确认撤回" }));
    await waitFor(() => expect(studentApi.withdrawEnrollment).toHaveBeenCalledWith("en-1", "3"));
    expect(studentApi.dropCheck).not.toHaveBeenCalled();
  });

  it("学习历史按学期展示成绩与实验入口", async () => {
    vi.mocked(meApi.learningHistory).mockResolvedValue({ years: [{ university_year: 1, academic_year: "2026-2027", terms: [{ term_id: "term-1", code: "fall", name: "秋季学期", courses: [{
      course_id: "course-1", course_code: "CS101", course_title: "编程基础", class_type: "TEACHING", enrollment: { public_id: "en-1", cycle_no: 1, status: "ACTIVE", activated_at: null, ended_at: null },
      experiments: [{ task_id: "task-1", publication_id: "pub-1", title: "函数练习", status: "COMPLETED", progress: 100, completed_at: null, decision: "APPROVE", score: "98.00" }],
    }] }] }] });
    show(<LearningHistory />);
    expect(await screen.findByText("秋季学期")).toBeInTheDocument();
    expect(screen.getByText(/98.00 分/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "函数练习" })).toHaveAttribute("href", "/experiments/task-1");
  });
});

describe("课程与实验助手", () => {
  it("新QueryClient打开助手恢复本次登录消息，无需再次发送", async () => {
    const session = { public_id: "existing-session", course_id: "course-1", enrollment_id: "en-1", task_id: null,
      mode: "KNOWLEDGE_QA" as const, status: "ACTIVE", profile_id: "profile-1", profile_version: 1, row_version: 1 };
    vi.mocked(agentApi.findSession).mockResolvedValue(session);
    vi.mocked(agentApi.session).mockResolvedValue(session);
    vi.mocked(agentApi.messages).mockResolvedValue(list([message("persisted", "ASSISTANT", "本次登录保留的回答")]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    expect(await screen.findByText("本次登录保留的回答")).toBeVisible();
    expect(agentApi.findSession).toHaveBeenCalledWith("course-1", "KNOWLEDGE_QA", undefined);
    expect(agentApi.sendMessage).not.toHaveBeenCalled();
    expect(agentApi.createCourseSession).not.toHaveBeenCalled();
  });

  it("重新登录后服务返回空消息，不从旧指针恢复上次登录的回答", async () => {
    const client = show(<CourseAgent courseId="course-1" />);
    client.setQueryData(keys.activeAgentSession("course-1"), "old-login-session");
    client.setQueryData(keys.agentMessages("old-login-session"), list([message("old", "ASSISTANT", "上次登录私有回答")]));
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    await waitFor(() => expect(agentApi.findSession).toHaveBeenCalled());
    expect(screen.queryByText("上次登录私有回答")).not.toBeInTheDocument();
    expect(agentApi.messages).not.toHaveBeenCalledWith("old-login-session");
  });
  it.each(directResearch.cases)("renders persisted direct research response: $case", async (record) => {
    // Captured from actual research_answer -> persistence -> message_data -> JSONRenderer.
    // Only the HTTP transport is mocked here; state is not assembled by this UI test.
    const reply = record.response as AgentMessage;
    const hints: Record<string, string | null> = {
      "direct-success": "已读取网页资料并结合问题整理回答。",
      "direct-failure": "未能读取网页正文；本次回答没有可核验的网页依据。",
      "direct-unrelated": "未找到与本次问题相关的正文依据；已读取的无关页面不能支持回答。",
      "direct-unsupported": "已读取网页，但本次回答的引用尚未获得正文核验支持。",
      "direct-mixed": "已读取网页资料并结合问题整理回答。",
      "direct-partial": "部分网页读取失败；已核对引用与成功读取的相关正文。",
      "course-only": null,
    };
    expect(reply.web_search).toBeNull();
    expect(record.search_calls).toBe(0);
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: record.prompt } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    const hint = hints[record.case];
    if (hint) expect(await screen.findByText(hint)).toBeVisible();
    else {
      expect(await screen.findByText("课程正文：Python是一种编程语言。 [1]")).toBeVisible();
      expect(screen.queryByText(/已读取网页|联网搜索|未能读取网页|搜索结果/)).not.toBeInTheDocument();
    }
    if (record.case === "direct-mixed") {
      fireEvent.click(screen.getByText("课程资料来源（1）"));
      fireEvent.click(screen.getByText("网页资料来源（1）"));
      expect(screen.getByText("[1] 课程讲义")).toBeVisible();
      expect(screen.getByRole("link", { name: "Python documentation" }).parentElement)
        .toHaveTextContent("[2] Python documentation");
    }
    if (["direct-failure", "direct-unrelated", "direct-unsupported"].includes(record.case)) {
      expect(screen.queryByText("已读取网页资料并结合问题整理回答。")).not.toBeInTheDocument();
    }
  });

  it("教师更换配置后可重新建立实验对话", async () => {
    const client = show(<CourseAgent courseId="course-1" taskId="task-1" />);
    client.setQueryData(keys.activeAgentSession("course-1", "task-1"), "old-session");
    vi.mocked(agentApi.findSession).mockResolvedValue({ public_id: "old-session", course_id: "course-1", enrollment_id: "en-1", task_id: "task-1", mode: "KNOWLEDGE_QA", status: "ACTIVE", profile_id: "retired-profile", profile_version: 1, row_version: 1 });
    vi.mocked(agentApi.session).mockResolvedValue({ public_id: "old-session", course_id: "course-1", enrollment_id: "en-1", task_id: "task-1",
      mode: "KNOWLEDGE_QA", status: "ACTIVE", profile_id: "retired-profile", profile_version: 1, row_version: 1 });
    fireEvent.click(screen.getByRole("button", { name: "实验助手" }));
    fireEvent.click(await screen.findByRole("button", { name: "开始新对话" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "检查新代码" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    await waitFor(() => expect(agentApi.createTaskSession).toHaveBeenCalledWith("task-1", "KNOWLEDGE_QA"));
    expect(agentApi.sendMessage).toHaveBeenCalledWith("session-1", "检查新代码");
  });

  it("未开放时提示联系教师，重新检查后恢复当前实验提问", async () => {
    vi.mocked(agentApi.courseProfile).mockRejectedValueOnce(new ApiError({ status: 404, url: "", method: "GET", kind: "not-found",
      payload: { code: "RESOURCE_NOT_FOUND", message: "资源不存在" } }));
    show(<CourseAgent courseId="course-1" taskId="task-1" />);
    fireEvent.click(screen.getByRole("button", { name: "实验助手" }));
    expect(await screen.findByText(/请联系教师在课程页“开发助手”中开启/)).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "重新检查开放状态" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "如何检查代码" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    await waitFor(() => expect(agentApi.createTaskSession).toHaveBeenCalledWith("task-1", "KNOWLEDGE_QA"));
  });

  it("助手配置为空时保留学生页面并显示不可用状态", async () => {
    vi.mocked(agentApi.courseProfile).mockResolvedValue({
      course_id: "course-1", enrollment_id: "en-1", profile: null,
      capabilities: null,
    } as never);
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    expect(await screen.findByText("该课程暂未配置学习助手")).toBeVisible();
    expect(screen.queryByText(/public_id|Cannot read properties/)).not.toBeInTheDocument();
  });

  it("助手配置请求失败时显示可恢复的不可用状态", async () => {
    vi.mocked(agentApi.courseProfile).mockRejectedValue(new Error("network details"));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    expect(await screen.findByText("当前课程暂时无法使用学习助手，请稍后重试。")).toBeVisible();
    expect(screen.queryByText("network details")).not.toBeInTheDocument();
  });

  it("整个助手响应为 null 时不发起会话请求", async () => {
    vi.mocked(agentApi.courseProfile).mockResolvedValue(null);
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    expect(await screen.findByText("该课程暂未配置学习助手")).toBeVisible();
    expect(agentApi.findSession).not.toHaveBeenCalled();
  });

  it.each(["404", "null"])("会话创建返回 %s 时显示不可用状态", async (scenario) => {
    if (scenario === "null") vi.mocked(agentApi.createCourseSession).mockResolvedValue(null as never);
    else vi.mocked(agentApi.createCourseSession).mockRejectedValue(new ApiError({
      status: 404, url: "", method: "POST", kind: "not-found", payload: { code: "RESOURCE_NOT_FOUND", message: "internal details" },
    }));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "问题" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect((await screen.findAllByText("当前课程暂时无法使用学习助手，请稍后重试。"))[0]).toBeVisible();
    expect(agentApi.sendMessage).not.toHaveBeenCalled();
    expect(screen.queryByText("internal details")).not.toBeInTheDocument();
  });

  it("快速切课后旧课程的迟到空配置不覆盖新课程", async () => {
    const available = await agentApi.courseProfile("course-2");
    let finish!: (value: Awaited<ReturnType<typeof agentApi.courseProfile>>) => void;
    vi.mocked(agentApi.courseProfile).mockImplementation((id) => id === "course-1"
      ? new Promise(resolve => { finish = resolve; }) : Promise.resolve(available));
    vi.mocked(studentApi.myEnrollments).mockResolvedValue(list([
      enrollment, { ...enrollment, public_id: "en-2", course_id: "course-2", course_title: "正常课程" },
    ]));
    show(<StudentAgent />);
    fireEvent.click(screen.getByRole("button", { name: "学习助手" }));
    fireEvent.change(await screen.findByLabelText("助手课程"), { target: { value: "course-1" } });
    await waitFor(() => expect(finish).toBeDefined());
    fireEvent.click(screen.getByRole("button", { name: "切换课程" }));
    fireEvent.change(screen.getByLabelText("助手课程"), { target: { value: "course-2" } });
    expect(await screen.findByLabelText("向助手提问")).toBeVisible();
    await act(async () => finish(null));
    expect(screen.getByLabelText("向助手提问")).toBeVisible();
    expect(screen.queryByText("该课程暂未配置学习助手")).not.toBeInTheDocument();
    expect(screen.getByText("正常课程")).toBeVisible();
  });

  beforeEach(() => {
    vi.mocked(agentApi.courseProfile).mockResolvedValue({ course_id: "course-1", enrollment_id: "en-1", profile: { public_id: "profile-1", modes: ["KNOWLEDGE_QA"], status: "ACTIVE", version_no: 1, row_version: 1 }, capabilities: { modes: ["KNOWLEDGE_QA"], tool_risk: null } });
    const session = { public_id: "session-1", course_id: "course-1", enrollment_id: "en-1", task_id: null, mode: "KNOWLEDGE_QA" as const, status: "ACTIVE", profile_id: "profile-1", profile_version: 1, row_version: 1 };
    vi.mocked(agentApi.createCourseSession).mockResolvedValue(session);
    vi.mocked(agentApi.createTaskSession).mockResolvedValue({ ...session, task_id: "task-1" });
    vi.mocked(agentApi.session).mockResolvedValue(session);
    vi.mocked(agentApi.messages).mockResolvedValue(list([]));
    vi.mocked(agentApi.sendMessage).mockResolvedValue(message("user-1", "USER", "问题"));
  });

  it("首页助手仅允许选择已加入课程，切换课程后重新建立对应范围的对话", async () => {
    vi.mocked(studentApi.myEnrollments).mockResolvedValue(list([
      enrollment, { ...enrollment, public_id: "en-2", course_id: "course-2", course_title: "数据结构" },
      { ...enrollment, public_id: "en-pending", course_id: "course-pending", course_title: "待审核课程", status: "PENDING" },
    ]));
    show(<StudentAgent />);
    expect(studentApi.myEnrollments).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "学习助手" }));
    const picker = await screen.findByRole("combobox", { name: "助手课程" });
    expect(screen.queryByRole("option", { name: "待审核课程" })).not.toBeInTheDocument();
    expect(agentApi.courseProfile).not.toHaveBeenCalled();
    fireEvent.change(picker, { target: { value: "course-1" } });
    const input = await screen.findByLabelText("向助手提问");
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();
    expect(screen.queryByText("辅助模式")).not.toBeInTheDocument();
    fireEvent.change(input, { target: { value: "问题" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    await waitFor(() => expect(agentApi.createCourseSession).toHaveBeenCalledWith("course-1", "KNOWLEDGE_QA"));
    fireEvent.click(screen.getByRole("button", { name: "切换课程" }));
    fireEvent.change(screen.getByRole("combobox", { name: "助手课程" }), { target: { value: "course-2" } });
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "问题" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    await waitFor(() => expect(agentApi.createCourseSession).toHaveBeenLastCalledWith("course-2", "KNOWLEDGE_QA"));
    expect(agentApi.createCourseSession).toHaveBeenNthCalledWith(1, "course-1", "KNOWLEDGE_QA");
    expect(agentApi.courseProfile).toHaveBeenLastCalledWith("course-2");
    expect(agentApi.createTaskSession).not.toHaveBeenCalled();
  });

  it("首页没有已加入课程时保留助手入口并显示加入课程提示", async () => {
    vi.mocked(studentApi.myEnrollments).mockResolvedValue(list([]));
    show(<StudentAgent />);
    fireEvent.click(screen.getByRole("button", { name: "学习助手" }));
    expect(await screen.findByText("先加入课程，再使用学习助手")).toBeInTheDocument();
    expect(agentApi.courseProfile).not.toHaveBeenCalled();
  });

  it("USER COMPLETE 不视为回复完成，等待 ASSISTANT 后再允许继续提问", async () => {
    const user = message("user-1", "USER", "什么是函数？");
    const reply = message("reply-1", "ASSISTANT", "函数是可复用的代码单元。");
    vi.mocked(agentApi.sendMessage).mockResolvedValue(user);
    vi.mocked(agentApi.feedback).mockResolvedValue({ public_id: "feedback-1", status: "OPEN" });
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    const input = await screen.findByLabelText("向助手提问");
    fireEvent.change(input, { target: { value: "什么是函数？" } });
    vi.mocked(agentApi.messages).mockResolvedValue(list([user]));
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect(await screen.findByLabelText("助手正在回复")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "发送" })).toBeDisabled();
    vi.mocked(agentApi.messages).mockResolvedValue(list([user, reply]));
    expect(await screen.findByText(reply.body, {}, { timeout: 4000 })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "有帮助" }));
    await waitFor(() => expect(agentApi.feedback).toHaveBeenCalledWith("reply-1", { rating: "USEFUL" }));
    expect(agentApi.sendMessage).toHaveBeenCalledTimes(1);
  });

  it("实验助手建立任务范围会话，工具决定携带工具状态版本", async () => {
    const reply = message("reply-1", "ASSISTANT", "请确认工具调用");
    reply.tool_calls = [{ public_id: "tool-1", session_id: "session-1", tool_name: "workspace.inspect", risk: "MEDIUM", state: { public_id: "state-1", status: "PENDING_APPROVAL", row_version: 7, output: null, error_code: "" } }];
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    vi.mocked(agentApi.decideToolCall).mockResolvedValue({ public_id: "state-1", status: "REJECTED", row_version: 8 });
    show(<CourseAgent courseId="course-1" taskId="task-1" />);
    fireEvent.click(screen.getByRole("button", { name: "实验助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "检查代码" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    fireEvent.click(await screen.findByRole("button", { name: "拒绝执行" }));
    await waitFor(() => expect(agentApi.decideToolCall).toHaveBeenCalledWith("tool-1", { decision: "REJECTED" }, 7));
    expect(agentApi.createTaskSession).toHaveBeenCalledWith("task-1", "KNOWLEDGE_QA");
    expect(agentApi.createCourseSession).not.toHaveBeenCalled();
  });

  it("课程资料不足时展示模型整理的答案和实际读取网页来源，不提供搜索跳转", async () => {
    const reply = { ...message("web-reply", "ASSISTANT", "Python 是程序设计语言。[1]"),
      web_search: { provider: "BAIDU" as const, status: "FOUND" as const,
        citation_status: "SUPPORTED" as const, relevance_status: "RELEVANT" as const,
        read_status: "SUCCEEDED" as const, url: "https://www.baidu.com/s?wd=Python" },
        citation_status: "CITED" as const,
        web_sources: [{ title: "Python 官方文档", url: "https://docs.python.org/zh-cn/", snippet: "<script>网页文字</script>", reference: 1,
          citations: [{ reference: 1, quote: "Python 是一种程序设计语言。", supported: true }] }],
    };
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "Python 是什么" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect(await screen.findByText("已读取网页资料并结合问题整理回答。")).toBeInTheDocument();
    fireEvent.click(screen.getByText("网页资料来源（1）"));
    expect(screen.getByRole("link", { name: "Python 官方文档" })).toHaveAttribute("href", "https://docs.python.org/zh-cn/");
    expect(screen.queryByRole("link", { name: "在百度查看" })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Python 官方文档" }).parentElement).toHaveTextContent("[1] Python 官方文档");
    expect(screen.getByText("<script>网页文字</script>")).toBeInTheDocument();
    expect(document.querySelector(".agent-citations script")).toBeNull();
    expect(screen.queryByText(/课程资料来源/)).not.toBeInTheDocument();
  });

  it("课程正文原文引用显示授权课程来源，不冒充网页已读取", async () => {
    const reply = { ...message("course-reply", "ASSISTANT", "课程原句。[1]"),
      citation_status: "CITED" as const,
      citations: [{ public_id: "course-citation", source_version_id: "course-source-v1",
        title: "课程讲义", snippet: "课程正文原句。", score: 1, accessible: true, asset_id: null }],
      research_status: null, web_search: null, web_sources: [],
    };
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "课程内容是什么" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect(await screen.findByText("课程原句。[1]")).toBeInTheDocument();
    fireEvent.click(screen.getByText("课程资料来源（1）"));
    expect(screen.getByText("[1] 课程讲义")).toBeInTheDocument();
    expect(screen.getByText("课程正文原句。")).toBeInTheDocument();
    expect(screen.queryByText(/网页资料来源/)).not.toBeInTheDocument();
    expect(screen.queryByText(/已读取网页资料/)).not.toBeInTheDocument();
  });

  it.each([undefined, "UNSUPPORTED" as const])("does not treat FOUND as supported without citation evidence (%s)", async (citationStatus) => {
    const reply = { ...message("unverified-search", "ASSISTANT", "本次尚未核实网页原文。"),
      web_search: { provider: "BING" as const, status: "FOUND" as const,
        citation_status: citationStatus, url: "https://www.bing.com/search?q=Python" },
      web_sources: [],
    };
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "Python 是什么" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect(await screen.findByText("已找到搜索结果，但未能读取可核验正文；本次回答不把搜索摘要当作网页原文。")).toBeInTheDocument();
    expect(screen.queryByText("已读取网页资料并结合问题整理回答。")).not.toBeInTheDocument();
  });

  it("distinguishes a failed search service from valid empty results", async () => {
    const reply = { ...message("failed-search", "ASSISTANT", "本次搜索失败，可稍后重试。"),
      web_search: { provider: "BING" as const, status: "FAILED" as const,
        url: "https://www.bing.com/search?q=Python", error_code: "TIMEOUT" }, web_sources: [],
    };
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "Python 是什么" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect(await screen.findByText("联网搜索服务暂时不可用，本次查询失败，请稍后重试。")).toBeInTheDocument();
    expect(screen.queryByText(/找到搜索结果但无法读取正文/)).not.toBeInTheDocument();
    expect(screen.queryByText(/网页资料来源/)).not.toBeInTheDocument();
  });

  it("hides persisted assistant tool-protocol text when structured calls are absent", async () => {
    const reply = message("legacy-protocol", "ASSISTANT",
      '<｜｜DSML｜｜ calls><｜｜DSML｜｜ invoke name="read_web_page"><｜｜DSML｜｜ parameter name="url">https://docs.example/</parameter>');
    vi.mocked(agentApi.messages).mockResolvedValue(list([reply]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: "读取网页" } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    expect(await screen.findByText("本次回答未能正常生成，请重试。")).toBeVisible();
    expect(screen.queryByText(/DSML|read_web_page|docs\.example/)).not.toBeInTheDocument();
    expect(screen.queryByText(/工具执行失败/)).not.toBeInTheDocument();
  });

  it("完成消息前显示真实流式快照，过滤导读并渲染粗体，关闭时清理连接", async () => {
    const listeners: Record<string, (event: MessageEvent) => void> = {};
    const close = vi.fn();
    const urls: string[] = [];
    vi.stubGlobal("EventSource", class {
      constructor(url: string) { urls.push(url); }
      addEventListener(type: string, handler: (event: MessageEvent) => void) { listeners[type] = handler; }
      close = close;
    });
    const user = message("user-stream", "USER", "解释栈");
    vi.mocked(agentApi.sendMessage).mockResolvedValue(user);
    vi.mocked(agentApi.messages).mockResolvedValue(list([user]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: user.body } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    await waitFor(() => expect(urls[0]).toContain("/session-1/messages/user-stream/stream"));
    act(() => listeners.snapshot!(new MessageEvent("snapshot", { data: JSON.stringify({ body: "## 导读\n下面解释栈\n\n**栈**是后进先出的结构。" }) })));
    expect(await screen.findByText("栈")).toHaveProperty("tagName", "STRONG");
    expect(screen.queryByText("下面解释栈")).not.toBeInTheDocument();
    expect(screen.getByText(user.body).closest("article")).toHaveClass("agent-message-user");
    expect(screen.getByText("栈").closest("article")).toHaveClass("agent-message-assistant");
    expect(screen.getByRole("button", { name: "发送" })).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "关闭助手" }));
    expect(close).toHaveBeenCalled();
  });

  it("管理撤销的流事件立即隐藏旧消息、来源和诊断，并忽略迟到快照", async () => {
    const listeners: Record<string, (event: MessageEvent) => void> = {};
    const close = vi.fn();
    vi.stubGlobal("EventSource", class {
      addEventListener(type: string, handler: (event: MessageEvent) => void) { listeners[type] = handler; }
      close = close;
    });
    const user = message("revoked-user", "USER", "旧登录提问");
    vi.mocked(agentApi.sendMessage).mockResolvedValue(user);
    vi.mocked(agentApi.messages).mockResolvedValue(list([user]));
    show(<CourseAgent courseId="course-1" />);
    fireEvent.click(screen.getByRole("button", { name: "课程助手" }));
    fireEvent.change(await screen.findByLabelText("向助手提问"), { target: { value: user.body } });
    fireEvent.click(screen.getByRole("button", { name: "发送" }));
    await waitFor(() => expect(listeners["session-ended"]).toBeDefined());
    act(() => listeners.snapshot!(new MessageEvent("snapshot", { data: JSON.stringify({ body: "撤销前正文" }) })));
    expect(await screen.findByText("撤销前正文")).toBeVisible();
    act(() => listeners["session-ended"]!(new MessageEvent("session-ended", { data: "{}" })));
    expect(await screen.findByText("登录已失效，请重新登录。")).toBeVisible();
    act(() => listeners.snapshot!(new MessageEvent("snapshot", { data: JSON.stringify({ body: "本次回答未能正常生成，请重试。" }) })));
    expect(screen.queryByText("本次回答未能正常生成，请重试。")).not.toBeInTheDocument();
    expect(screen.queryByText(user.body)).not.toBeInTheDocument();
    expect(screen.queryByText("撤销前正文")).not.toBeInTheDocument();
    expect(close).toHaveBeenCalled();
  });
});
