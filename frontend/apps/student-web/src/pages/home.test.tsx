import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { assessmentApi, studentApi, taskApi, timetableApi } from "@edu/api-client";
import type { Assessment, Task } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Home } from "./home";

vi.mock("@edu/api-client", () => ({
  taskApi: { list: vi.fn() },
  studentApi: { myEnrollments: vi.fn(), dashboard: vi.fn() },
  assessmentApi: { get: vi.fn(), explainAnswer: vi.fn() },
  timetableApi: { retrieve: vi.fn() },
}));

const now = new Date(2026, 11, 6, 12);
const month = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
const list = (rows: Task[]) => ({ rows, page: 1, pageSize: 50, total: rows.length });
function tasks(count: number, day = "10"): Task[] {
  return Array.from({ length: count }, (_, index) => ({
    public_id: `task-${day}-${index + 1}`, course_id: "course-1", publication_id: "pub-1",
    title: `${day}日任务${index + 1}`, status: "ASSIGNED", progress: 0,
    window_start: `${month}-${day}T12:00:00`, effective_deadline: `${month}-${day}T18:00:00`,
    allowed_actions: index === 8 ? ["enter"] : [], blockers: [], row_version: "1",
  }));
}

let client: QueryClient;
beforeEach(() => {
  vi.useFakeTimers({ toFake: ["Date"] });
  vi.setSystemTime(now);
  vi.resetAllMocks();
  vi.mocked(studentApi.myEnrollments).mockResolvedValue({ rows: [], page: 1, pageSize: 100, total: 0 });
  vi.mocked(studentApi.dashboard).mockResolvedValue({});
  const term = { public_id: "current", name: "当前学期", code: "CURRENT" };
  vi.mocked(timetableApi.retrieve).mockResolvedValue({
    term, terms: [term], schedules: [],
    classes: [{ course_id: "course-1", course_code: "A01", course_title: "编程基础", instructor_name: "王老师" }],
  });
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
});
afterEach(() => { cleanup(); client.clear(); vi.useRealTimers(); });

function show(rows: Task[]) {
  vi.mocked(taskApi.list).mockResolvedValue(list(rows));
  render(<QueryClientProvider client={client}><MemoryRouter><Routes>
    <Route path="/" element={<Home />} />
    <Route path="/experiments/:id" element={<div>任务详情页面</div>} />
    <Route path="/experiments/:id/assessment" element={<div>轻量答题页面</div>} />
  </Routes></MemoryRouter></QueryClientProvider>);
}

const taskButtons = () => screen.getAllByRole("button", { name: /10日任务/ });

it("保留课表加载期间选择的日期", async () => {
  const term = { public_id: "current", name: "当前学期", code: "CURRENT" };
  type Timetable = Awaited<ReturnType<typeof timetableApi.retrieve>>;
  let finish!: (data: Timetable) => void;
  vi.mocked(timetableApi.retrieve).mockReturnValue(new Promise((resolve) => { finish = resolve; }));
  show(tasks(1));
  fireEvent.click(screen.getByRole("button", { name: /12 日.*无待办任务/ }));
  await act(async () => finish({ term, terms: [term], schedules: [],
    classes: [{ course_id: "course-1", course_code: "A01", course_title: "编程基础", instructor_name: "王老师" }] }));
  expect(await screen.findByRole("combobox", { name: "课表学期" })).toHaveValue("current");
  expect(screen.getByRole("button", { name: /12 日.*无待办任务/ })).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByText("当天没有待办")).toBeInTheDocument();
});

it("新实验从日历进入轻量答题，不进入旧工作台", async () => {
  show(tasks(1).map(task => ({ ...task, assessment_available: true, allowed_actions: ["enter"],
    window_start: new Date(Date.now() - 60_000).toISOString(), effective_deadline: new Date(Date.now() + 60_000).toISOString() })));
  fireEvent.click(await screen.findByRole("button", { name: /10日任务1/ }));
  expect(await screen.findByText("轻量答题页面")).toBeInTheDocument();
});

it("答题窗口结束后不再列入日历待办，全部实验仍可查看", async () => {
  show(tasks(1).map(task => ({ ...task, assessment_available: true,
    window_start: new Date(Date.now() - 86_400_000).toISOString(), effective_deadline: new Date(Date.now() - 60_000).toISOString() })));
  expect(await screen.findByText("暂无待办任务")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /10日任务1/ })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "12 月 6 日，无待办任务" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "全部实验" }));
  expect(within(screen.getByRole("dialog")).getByRole("button", { name: /10日任务1/ })).toBeInTheDocument();
});

it("截止时刻、窗口结束和过期状态均排除，个人延期按实际截止时间保留", async () => {
  const base = { ...tasks(1)[0]!, window_start: new Date(Date.now() - 60_000).toISOString() };
  const past = new Date(Date.now() - 1).toISOString();
  const future = new Date(Date.now() + 60_000).toISOString();
  show([
    { ...base, public_id: "at-deadline", title: "恰好截止", effective_deadline: new Date().toISOString() },
    { ...base, public_id: "window-end", title: "窗口已结束", effective_deadline: undefined, window_end: past },
    { ...base, public_id: "expired", title: "后端已过期", status: "EXPIRED" as Task["status"], effective_deadline: future },
    { ...base, public_id: "extension", title: "个人延期实验", window_end: past, effective_deadline: future },
  ]);
  expect(await screen.findByRole("button", { name: /个人延期实验/ })).toBeInTheDocument();
  expect(screen.getByText(/1 项待办$/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /6 日，1 项待办任务/ })).toBeInTheDocument();
  for (const title of ["恰好截止", "窗口已结束", "后端已过期"]) {
    expect(screen.queryByRole("button", { name: new RegExp(title) })).not.toBeInTheDocument();
  }
});

it("页面保持打开到截止时间后自动移除待办与日历计数", async () => {
  vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
  const deadline = Date.now() + 1000;
  show(tasks(1).map(task => ({ ...task,
    window_start: new Date(Date.now() - 60_000).toISOString(),
    effective_deadline: new Date(deadline).toISOString(),
  })));
  await act(async () => { await vi.advanceTimersByTimeAsync(50); });
  expect(screen.getByRole("button", { name: /10日任务1/ })).toBeInTheDocument();
  await act(async () => { await vi.advanceTimersByTimeAsync(950); });
  expect(screen.queryByRole("button", { name: /10日任务1/ })).not.toBeInTheDocument();
  expect(screen.getByText("暂无待办任务")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "12 月 6 日，无待办任务" })).toBeInTheDocument();
});

it.each(["focus", "visibilitychange"])("页面从后台恢复（%s）时重新核对截止时间", async event => {
  show(tasks(1).map(task => ({ ...task,
    window_start: new Date(Date.now() - 60_000).toISOString(),
    effective_deadline: new Date(Date.now() + 1000).toISOString(),
  })));
  await screen.findByRole("button", { name: /10日任务1/ });
  vi.setSystemTime(Date.now() + 2000);
  act(() => (event === "focus" ? window : document).dispatchEvent(new Event(event)));
  expect(screen.getByText("暂无待办任务")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /10日任务1/ })).not.toBeInTheDocument();
});

it("慢请求跨过截止时间才返回时不会使用页面打开时的旧时间", async () => {
  let finish!: (data: ReturnType<typeof list>) => void;
  const pending = new Promise<ReturnType<typeof list>>(resolve => { finish = resolve; });
  vi.mocked(taskApi.list).mockReturnValueOnce(pending);
  show([]);
  await waitFor(() => expect(taskApi.list).toHaveBeenCalled());
  const rows = tasks(1).map(task => ({ ...task,
    window_start: new Date(Date.now() - 60_000).toISOString(),
    effective_deadline: new Date(Date.now() + 1000).toISOString(),
  }));
  vi.setSystemTime(Date.now() + 2000);
  await act(async () => finish(list(rows)));
  expect(await screen.findByText("暂无待办任务")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /10日任务1/ })).not.toBeInTheDocument();
});

it("全部实验弹窗内逐题解析已截止实验，仍可进入未截止实验答题", async () => {
  const base = tasks(1)[0]!;
  const closed = { ...base, public_id: "closed", title: "已截止实验", status: "SUBMITTED" as const,
    assessment_available: true, window_start: new Date(Date.now() - 120_000).toISOString(),
    effective_deadline: new Date(Date.now() - 60_000).toISOString() };
  const active = { ...closed, public_id: "active", title: "未截止实验", status: "IN_PROGRESS" as const,
    effective_deadline: new Date(Date.now() + 60_000).toISOString() };
  vi.mocked(assessmentApi.get).mockResolvedValue({ direct_assessment: true, questions: [
    { id: "choice", title: "选择题甲", task_type: "SINGLE_CHOICE", ai_explanation_available: true,
      description: "栈按什么顺序出栈？", options: [{ id: "a", text: "后进先出" }] },
    { id: "code", title: "编程题乙", task_type: "PROGRAMMING", ai_explanation_available: true,
      description: "输出数组的最大值。", instructions: "使用标准输入输出。", samples: [{ input: "2 4 8", output: "8" }] },
    { id: "waiting", ai_explanation_available: true, title: "选择题丙", task_type: "MULTIPLE_CHOICE", options: [] },
  ] } as Assessment);
  vi.mocked(assessmentApi.explainAnswer).mockImplementation(async (_taskId, questionId) => ({
    reason: questionId === "code" ? "边界条件分析" : "选项分析", next_step: "再检查一个样例。",
    solution_language: questionId === "code" ? "python" : "", solution_verified: false,
    solution_files: questionId === "code" ? [{ path: "main.py", content: "print(max(map(int, input().split())))" }] : [],
  }));

  show([closed, active]);
  const opener = screen.getByRole("button", { name: "全部实验" });
  opener.focus();
  fireEvent.click(opener);
  const dialog = within(await screen.findByRole("dialog", { name: "全部实验" }));
  fireEvent.click(await dialog.findByRole("button", { name: /已截止实验/ }));
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  expect(screen.getByRole("dialog", { name: "已截止实验" })).toBeInTheDocument();
  const choiceList = await dialog.findByRole("list", { name: "选择题列表" });
  const programList = dialog.getByRole("list", { name: "编程题列表" });
  expect(dialog.getByRole("heading", { name: "选择题（2 题）" })).toBeVisible();
  expect(dialog.getByRole("heading", { name: "编程题（1 题）" })).toBeVisible();
  const choiceRows = choiceList.querySelectorAll<HTMLElement>(":scope > li");
  const programRows = programList.querySelectorAll<HTMLElement>(":scope > li");
  const rows = [choiceRows[0]!, programRows[0]!, choiceRows[1]!];
  expect(rows).toHaveLength(3);
  expect(within(rows[0]!).getByText("栈按什么顺序出栈？")).toBeVisible();
  expect(within(rows[0]!).getByText("后进先出")).toBeVisible();
  expect(within(rows[1]!).getByText("输出数组的最大值。")).toBeVisible();
  expect(within(rows[1]!).getByText("使用标准输入输出。")).toBeVisible();
  expect(within(rows[1]!).getByText("2 4 8")).toBeVisible();
  expect(within(rows[1]!).getByText("8")).toBeVisible();
  fireEvent.click(within(rows[0]!).getByRole("button", { name: "AI 解析" }));
  expect(await within(rows[0]!).findByText("选项分析")).toBeInTheDocument();
  fireEvent.click(within(rows[1]!).getByRole("button", { name: "AI 解析" }));
  expect(await within(rows[1]!).findByText("边界条件分析")).toBeInTheDocument();
  expect(within(rows[1]!).getByText("print(max(map(int, input().split())))")).toBeVisible();
  expect(assessmentApi.explainAnswer).toHaveBeenNthCalledWith(1, "closed", "choice");
  expect(assessmentApi.explainAnswer).toHaveBeenNthCalledWith(2, "closed", "code");
  fireEvent.click(within(rows[2]!).getByRole("button", { name: "AI 解析" }));
  expect(await within(rows[2]!).findByText("选项分析")).toBeVisible();
  expect(assessmentApi.explainAnswer).toHaveBeenNthCalledWith(3, "closed", "waiting");
  expect(screen.queryByText("成绩发布后可用。")).not.toBeInTheDocument();
  expect(screen.queryByText("任务详情页面")).not.toBeInTheDocument();

  fireEvent.click(dialog.getByRole("button", { name: "返回实验列表" }));
  expect(screen.getByRole("dialog", { name: "全部实验" })).toBeInTheDocument();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(opener).toHaveFocus();

  fireEvent.click(opener);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: /未截止实验/ }));
  expect(await screen.findByText("轻量答题页面")).toBeInTheDocument();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("待办包含接口后续页的任务且不显示学习概览", async () => {
  const firstPage = tasks(100, "11").map(task => ({ ...task, course_id: "past-course" }));
  vi.mocked(taskApi.list).mockResolvedValueOnce({ ...list(firstPage), pageSize: 100, total: 101 });
  show(tasks(1));
  expect(await screen.findByRole("button", { name: /编程基础.*10日任务1/ })).toBeInTheDocument();
  expect(taskApi.list).toHaveBeenLastCalledWith({ page_size: 100, page: 2 });
  expect(screen.queryByText("学习概览")).not.toBeInTheDocument();
});

it("7 项任务分为 3、3、1 项，保留总数并禁用首尾翻页", async () => {
  show(tasks(7));
  await screen.findByRole("navigation", { name: "待完成任务分页" });
  expect(taskButtons()).toHaveLength(3);
  expect(screen.getByText(/7 项待办$/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "上一页" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  expect(taskButtons()).toHaveLength(3);
  expect(screen.getByRole("button", { name: /10日任务5/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /10日任务1\D/ })).not.toBeInTheDocument();
  expect(screen.getByText("第 2 / 3 页")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "下一页" }));
  expect(taskButtons()).toHaveLength(1);
  expect(screen.getByText("第 3 / 3 页")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "下一页" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "上一页" }));
  expect(screen.getByText("第 2 / 3 页")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /10日任务5/ }));
  expect(screen.getByText("任务详情页面")).toBeInTheDocument();
});

it("旧格式任务仍可查看详情但不再进入工作台", async () => {
  show(tasks(9));
  const next = await screen.findByRole("button", { name: "下一页" });
  fireEvent.click(next);
  fireEvent.click(next);
  fireEvent.click(screen.getByRole("button", { name: /10日任务9/ }));
  expect(screen.getByText("任务详情页面")).toBeInTheDocument();
});

it("日历跳过已完成任务，优先定位到最近的未完成日期", async () => {
  show([
    ...tasks(1, "10").map((task) => ({ ...task, status: "COMPLETED" as const, progress: 100 })),
    ...tasks(1, "11"),
  ]);
  expect(await screen.findByRole("button", { name: /11日任务1/ })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /10日任务1/ })).not.toBeInTheDocument();
});

it("切换日期及返回原日期均回到第一页，空日期显示空状态", async () => {
  show([...tasks(9), ...tasks(5, "11")]);
  fireEvent.click(await screen.findByRole("button", { name: "下一页" }));
  fireEvent.click(screen.getByRole("button", { name: /11 日.*5 项待办任务/ }));
  expect(screen.getByText("第 1 / 2 页")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /11日任务1/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /10 日.*9 项待办任务/ }));
  expect(screen.getByText("第 1 / 3 页")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /12 日.*无待办任务/ }));
  expect(screen.getByText("当天没有待办")).toBeInTheDocument();
  expect(screen.queryByRole("navigation", { name: "待完成任务分页" })).not.toBeInTheDocument();
});

it("刷新后任务减少时回落到有效末页", async () => {
  show(tasks(9));
  const next = await screen.findByRole("button", { name: "下一页" });
  fireEvent.click(next);
  fireEvent.click(next);
  act(() => { client.setQueryData(keys.tasks({ scope: "my" }), list(tasks(4))); });
  await waitFor(() => expect(screen.getByText("第 2 / 2 页")).toBeInTheDocument());
  expect(taskButtons()).toHaveLength(1);
  expect(screen.getByRole("button", { name: /10日任务4/ })).toBeInTheDocument();
  act(() => { client.setQueryData(keys.tasks({ scope: "my" }), list(tasks(3))); });
  await waitFor(() => expect(taskButtons()).toHaveLength(3));
  expect(screen.queryByRole("navigation", { name: "待完成任务分页" })).not.toBeInTheDocument();
  act(() => { client.setQueryData(keys.tasks({ scope: "my" }), list(tasks(9))); });
  expect(await screen.findByText("第 1 / 3 页")).toBeInTheDocument();
});

it.each([0, 1, 3])("%i 项任务不显示分页导航", async (count) => {
  show(tasks(count));
  if (count) await screen.findByRole("button", { name: /10日任务1/ });
  else await screen.findByText("暂无待办任务");
  expect(screen.queryByRole("navigation", { name: "待完成任务分页" })).not.toBeInTheDocument();
});

it("学期切换同步更新排课规则、教学班索引和待办，已选日期回到新学期的待办", async () => {
  const terms = ["current", "past"].map(id => ({ public_id: id, name: id, code: id }));
  vi.mocked(timetableApi.retrieve).mockImplementation(async options => {
    const past = options?.term_id === "past";
    const term = terms[past ? 1 : 0]!;
    const course = { course_id: past ? "course-2" : "course-1", course_code: "CS101",
      course_title: past ? "往期编程" : "本期编程", instructor_name: "王老师" };
    return { term, terms, classes: [course], schedules: [{ ...course, source: "PLATFORM", class_type: "TEACHING",
      term_id: term.public_id, weekday: 3, start_period: 1, end_period: 2, week_start: 2, week_end: 10,
      week_parity: "EVEN", classroom: "A201" }] };
  });
  show([...tasks(1), ...tasks(1, "11").map(task => ({ ...task, course_id: "course-2" }))]);
  expect(await screen.findByRole("button", { name: /10日任务1/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "周课表" }));
  expect(screen.getByText(/A201.*双周/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /12 日.*无待办任务/ }));
  fireEvent.change(screen.getByLabelText("课表学期"), { target: { value: "past" } });
  expect(await screen.findByRole("button", { name: /11日任务1/ })).toBeInTheDocument();
  expect(screen.queryByText("本期编程")).not.toBeInTheDocument();
  expect(screen.getByRole("link", { name: /往期编程.*王老师/ })).toHaveAttribute("href", "/courses/course-2");
});
