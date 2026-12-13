import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { assessmentApi, labAssessmentApi, type Assessment, type Task } from "@edu/api-client";
import { AssessmentReview } from "./assessment-review";
import { ExperimentReviewDialog } from "./experiment-review-dialog";

vi.mock("@edu/api-client", () => ({
  assessmentApi: { get: vi.fn(), history: vi.fn(), explainAnswer: vi.fn(), reviewCode: vi.fn() },
  labAssessmentApi: { publishedGrade: vi.fn() },
}));

const choice = (number: number): Assessment["questions"][number] => ({
  id: `q-${number}`, title: `原题 ${number}`, sort_order: number, description: "选择正确选项", instructions: "", max_score: "5", ai_explanation_available: true,
  task_type: number === 9 ? "MULTIPLE_CHOICE" : "SINGLE_CHOICE",
  options: number === 9 ? [
    { id: "multi-first", text: "第一个正确选项" },
    { id: "multi-second", text: "未选中的选项" },
    { id: "multi-third", text: "第三个正确选项" },
  ] : [{ id: `option-${number}`, text: `正确选项 ${number}` }],
  correct_option_ids: number === 9 ? ["multi-first", "multi-third"] : [`option-${number}`],
});
const program = (number: number): Assessment["questions"][number] => ({
  id: `q-${number}`, title: `原题 ${number}`, sort_order: number, description: "输出读取的整数", instructions: "", max_score: "10", ai_explanation_available: true,
  task_type: "PROGRAMMING", allowed_languages: ["python"], selected_language: "python",
  samples: [{ input: "2", output: "2" }], starter_files: {}, limits: {}, review_code_available: true,
});
const choices = [1, 2, 3, 4, 5, 8, 9, 10];
const programs = [6, 7, 11, 12];
const paper: Assessment = {
  task_id: "task", questions: [
    ...[1, 2, 3, 4, 5].map(choice), ...[6, 7].map(program),
    ...[8, 9, 10].map(choice), ...[11, 12].map(program),
  ],
  sections: [{ kind: "CHOICE", status: "SUBMITTED", grading_status: "COMPLETED", submission_version: 1,
    score: "35", deadline: "2026-01-01T00:00:00Z", questions: [
      { id: "q-10", title: "原题 10", score: "5", max_score: "5", language: "" },
    ] }],
  all_submitted: true, review_only: true, choice_answers_visible: true,
  server_time: "2026-12-06T00:00:00Z", grades_published_at: "2026-12-05T00:00:00Z",
};

let client: QueryClient;
beforeEach(() => {
  vi.resetAllMocks();
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  vi.mocked(assessmentApi.get).mockResolvedValue(paper);
  vi.mocked(assessmentApi.history).mockResolvedValue([{
    kind: "CHOICE", version_no: 1, is_current: true, submitted_at: "2026-12-01T00:00:00Z", report: null,
    answers: [
      { question_id: "q-10", selected_option_ids: ["option-10"], language: "", snapshot_digest: null },
      { question_id: "q-9", selected_option_ids: ["multi-third", "multi-first"], language: "", snapshot_digest: null },
    ],
  }]);
  vi.mocked(labAssessmentApi.publishedGrade).mockResolvedValue({ score: "75", max_score: "80" } as never);
  vi.mocked(assessmentApi.explainAnswer).mockImplementation(async (_task, questionId) => ({
    reason: `解析 ${questionId}`, next_step: "复习本题", solution_verified: false,
    solution_language: questionId === "q-11" ? "python" : "",
    solution_files: questionId === "q-11" ? [{ path: "main.py", content: "print(int(input()))" }] : [],
  }));
});
afterEach(() => { cleanup(); client.clear(); });

async function show(surface: "答卷" | "弹窗", data = paper) {
  vi.mocked(assessmentApi.get).mockResolvedValue(data);
  const task = { public_id: "task", title: "混合来源实验", status: "COMPLETED", assessment_available: true,
    effective_deadline: "2026-01-01T00:00:00Z", allowed_actions: [], blockers: [] } as unknown as Task;
  render(<QueryClientProvider client={client}><MemoryRouter>
    {surface === "答卷" ? <AssessmentReview taskId="task" data={data} />
      : <ExperimentReviewDialog tasks={[task]} loading={false} error={null} onRetry={vi.fn()} onClose={vi.fn()} />}
  </MemoryRouter></QueryClientProvider>);
  if (surface === "弹窗") fireEvent.click(screen.getByRole("button", { name: /混合来源实验/ }));
}

it.each(["答卷", "弹窗"] as const)("%s将 AI 生成和文件追加的 12 题按题型分组，并使用原始题目 ID 解析", async surface => {
  await show(surface);
  const choiceGroup = within(await screen.findByRole("region", { name: "选择题" }));
  const programGroup = within(screen.getByRole("region", { name: "编程题" }));
  expect(choiceGroup.getByRole("heading", { name: "选择题（8 题）" })).toBeVisible();
  expect(programGroup.getByRole("heading", { name: "编程题（4 题）" })).toBeVisible();
  const titles = (group: typeof choiceGroup) => group.getAllByRole("heading")
    .filter(heading => heading.textContent?.includes("原题")).map(heading => heading.textContent);
  expect(titles(choiceGroup)).toEqual(choices.map((number, index) => `${index + 1}. 原题 ${number}`));
  expect(titles(programGroup)).toEqual(programs.map((number, index) => `${index + 1}. 原题 ${number}`));
  const regions = screen.getAllByRole("region").filter(region => ["选择题", "编程题"].includes(region.getAttribute("aria-label") ?? ""));
  expect(regions.map(region => region.getAttribute("aria-label"))).toEqual(["选择题", "编程题"]);

  const lateChoice = choiceGroup.getByRole("heading", { name: "8. 原题 10" }).closest(surface === "答卷" ? "article" : "li")!;
  fireEvent.click(within(lateChoice).getByRole("button", { name: "AI 解析" }));
  expect(await within(lateChoice).findByText("解析 q-10")).toBeVisible();
  expect(assessmentApi.explainAnswer).toHaveBeenLastCalledWith("task", "q-10");
  const lateProgram = programGroup.getByRole("heading", { name: "3. 原题 11" }).closest(surface === "答卷" ? "article" : "li")!;
  fireEvent.click(within(lateProgram).getByRole("button", { name: "AI 解析" }));
  expect(await within(lateProgram).findByText("print(int(input()))")).toBeVisible();
  expect(assessmentApi.explainAnswer).toHaveBeenLastCalledWith("task", "q-11");
  if (surface === "答卷") {
    expect(within(lateChoice).getByText("· 你的选择")).toBeVisible();
    expect(within(lateChoice).getByText("学生作答：A")).toBeVisible();
    const multiChoice = choiceGroup.getByRole("heading", { name: "7. 原题 9" }).closest("article")!;
    expect(within(multiChoice).getByText("学生作答：A、C")).toBeVisible();
    expect(within(lateChoice).getByText("本题得分 5 / 5")).toBeVisible();
  }
  expect(paper.questions.map(question => question.id)).toEqual(Array.from({ length: 12 }, (_, index) => `q-${index + 1}`));
});

it.each(["答卷", "弹窗"] as const)("%s随试卷动态显示 9 道选择题和 3 道编程题", async surface => {
  const data = { ...paper, questions: paper.questions.map(question => question.id === "q-7" ? choice(7) : question) };
  await show(surface, data);
  const choiceGroup = within(await screen.findByRole("region", { name: "选择题" }));
  const programGroup = within(screen.getByRole("region", { name: "编程题" }));
  expect(choiceGroup.getByRole("heading", { name: "选择题（9 题）" })).toBeVisible();
  expect(programGroup.getByRole("heading", { name: "编程题（3 题）" })).toBeVisible();
  expect(choiceGroup.getByRole("heading", { name: "6. 原题 7" })).toBeVisible();
  expect(choiceGroup.getByRole("heading", { name: "9. 原题 10" })).toBeVisible();
  expect(programGroup.getByRole("heading", { name: "1. 原题 6" })).toBeVisible();
  expect(programGroup.getByRole("heading", { name: "3. 原题 12" })).toBeVisible();
  expect(choiceGroup.getAllByRole("button", { name: "AI 解析" })).toHaveLength(9);
  expect(programGroup.getAllByRole("button", { name: "AI 解析" })).toHaveLength(3);
  const question = programGroup.getByRole("heading", { name: "2. 原题 11" }).closest(surface === "答卷" ? "article" : "li")!;
  fireEvent.click(within(question).getByRole("button", { name: "AI 解析" }));
  expect(await within(question).findByText("解析 q-11")).toBeVisible();
  expect(assessmentApi.explainAnswer).toHaveBeenLastCalledWith("task", "q-11");
});

it.each(["答卷", "弹窗"] as const)("%s只有编程题时不显示空的选择题分组", async surface => {
  await show(surface, { ...paper, questions: [program(6), program(7)] });
  expect(await screen.findByRole("region", { name: "编程题" })).toBeVisible();
  expect(screen.queryByRole("region", { name: "选择题" })).not.toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "1. 原题 6" })).toBeVisible();
});
