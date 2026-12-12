import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { labAssessmentApi, assessmentPartsApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { LabDesignDialog } from "./lab-design";

vi.mock("@edu/api-client", () => ({ labAssessmentApi: {
  environments: vi.fn(async () => ({ rows: [] })), suggest: vi.fn(),
  design: vi.fn(), saveDesign: vi.fn(),
}, teachingApi: { courseResource: vi.fn(async () => ({ rows: [{ public_id: "chapter", title: "排序算法" }], total: 1 })) }, assessmentPartsApi: { uploadTemplate: vi.fn() } }));
afterEach(() => { cleanup(); vi.clearAllMocks(); vi.mocked(labAssessmentApi.suggest).mockReset(); });

it.each([
  ["G10", 4, "update", "43.152185"],
  ["append-default", 4, "append", "43.152185"],
  ["append4", 4, "append", "43.152185"],
  ["fifty", 50, "update", "47.230235"],
] as const)("preserves untouched seconds and microseconds for %s", async (_name, count, mode, seconds) => {
  const questions = Array.from({ length: count }, (_, i) => ({ ...r12Draft("old").questions[i % 4]!, title: `已有题${i + 1}` }));
  const originalStart = `2026-12-11T17:28:${seconds}+08:00`;
  const originalEnd = `2026-12-13T09:29:${seconds}Z`;
  vi.mocked(labAssessmentApi.design).mockResolvedValue({
    public_id: "precision-draft", row_version: 2, title: "精度回归", environment_id: null,
    window_start: originalStart, window_end: originalEnd,
    design: { guidance: "原指导", report_requirements: "", part_maxima: { CHOICE: "100", PROGRAMMING: "0", REPORT: "0" },
      questions: questions.map(q => ({ task_type: q.task_type, title: q.title, description: q.description,
        question_spec: { options: q.options }, marking_spec: { correct_option_ids: q.correct_option_ids, explanation: q.explanation } })),
    },
  });
  vi.mocked(labAssessmentApi.suggest).mockResolvedValue({ ...r12Draft("new"), application_mode: mode,
    target_index: mode === "update" ? 1 : undefined, questions: [r12Draft("new").questions[1]!] });
  vi.mocked(labAssessmentApi.saveDesign).mockResolvedValue({ public_id: "precision-draft", row_version: 3 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><LabDesignDialog courseId="course" publicationId="precision-draft" onClose={() => {}} onSaved={() => {}} /></ToastProvider></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("与 AI 对话"), { target: { value: mode === "update" ? "仅第2题改为AD，其余保持" : "追加题目" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: `${mode === "update" ? 2 : count + 1}. 题2-new` });
  fireEvent.change(screen.getByLabelText("题干"), { target: { value: "保存前的题目编辑" } });
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(labAssessmentApi.saveDesign).toHaveBeenCalledWith("course", expect.objectContaining({
    window_start: originalStart, window_end: originalEnd,
    questions: expect.arrayContaining([expect.objectContaining({ description: "保存前的题目编辑" })]),
  }), { id: "precision-draft", version: 2 }));
  const saved = vi.mocked(labAssessmentApi.saveDesign).mock.calls[0]![1];
  expect(saved.questions).toHaveLength(mode === "update" ? count : count + 1);
  expect(saved.questions[0]).toMatchObject(questions[0]!);
  client.clear();
});

it("converts an actually edited local time while retaining the other original timestamp", async () => {
  vi.mocked(labAssessmentApi.design).mockResolvedValue({
    public_id: "time-draft", row_version: 1, title: "报告实验", environment_id: null,
    report_template: { asset_id: "time-template", file_name: "报告模板.docx" },
    window_start: "2026-12-11T17:28:43.152185+08:00", window_end: "2026-12-13T09:29:43.152185Z",
    design: { guidance: "原指导", report_requirements: "", part_maxima: { CHOICE: "0", PROGRAMMING: "0", REPORT: "100" }, questions: [] },
  });
  vi.mocked(labAssessmentApi.saveDesign).mockResolvedValue({ public_id: "time-draft", row_version: 2 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><LabDesignDialog courseId="course" publicationId="time-draft" onClose={() => {}} onSaved={() => {}} /></ToastProvider></QueryClientProvider>);
  fireEvent.change(await screen.findByLabelText("截止时间"), { target: { value: "2026-12-15T19:30" } });
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(labAssessmentApi.saveDesign).toHaveBeenCalledWith("course", expect.objectContaining({
    window_start: "2026-12-11T17:28:43.152185+08:00", window_end: new Date("2026-12-15T19:30").toISOString(),
  }), { id: "time-draft", version: 1 }));
  client.clear();
});

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><LabDesignDialog courseId="course" publicationId="" onClose={() => {}} onSaved={() => {}} /></ToastProvider></QueryClientProvider>);
  return client;
}

const r12Correction = "明确更正：第1题正确答案为A、B；第2题正确答案调整为A、D；第3题正确答案为B、D；第4题正确答案为A、B、C。请以本次更正覆盖之前要求，重新生成4道完整多选题，每题4选项。";
const r12Draft = (revision: string, application_mode: "replace" | "append" = "append") => ({
  guidance: `指导-${revision}`, report_requirements: "", application_mode,
  questions: Array.from({ length: 4 }, (_, i) => ({
    task_type: "MULTIPLE_CHOICE" as const, title: `题${i + 1}-${revision}`,
    description: `完整题干-${revision}`, explanation: `完整私有解析-${revision}`,
    options: [0, 1, 2, 3].map(n => ({ id: String(n), text: `选项${n}-${revision}` })),
    correct_option_ids: i === 1 && revision === "new" ? ["0", "3"] : ["0", "1"],
  })),
});

it("replaces four questions on explicit R12 regeneration and preserves edits on failure", async () => {
  vi.mocked(labAssessmentApi.suggest).mockResolvedValueOnce(r12Draft("old"))
    .mockResolvedValueOnce(r12Draft("new", "replace"))
    .mockRejectedValueOnce(new Error("语义复核失败"));
  const client = show();
  const input = await screen.findByLabelText("与 AI 对话");
  fireEvent.change(screen.getByLabelText("选择题数量（0 表示不生成）"), { target: { value: "4" } });
  fireEvent.change(input, { target: { value: "生成4道多选题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "4. 题4-old" });
  fireEvent.change(input, { target: { value: r12Correction } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "2. 题2-new" });
  expect(screen.getByLabelText("实验指导")).toHaveValue("指导-new");
  expect(within(screen.getByRole("navigation", { name: "题目列表" })).getAllByRole("button")).toHaveLength(4);
  expect(screen.queryByRole("button", { name: "1. 题1-old" })).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "2. 题2-new" }));
  expect(screen.getAllByRole("checkbox").map(c => (c as HTMLInputElement).checked)).toEqual([true, false, false, true]);
  fireEvent.change(screen.getByLabelText("题目解析（成绩发布后可见）"), { target: { value: "教师未保存解析" } });
  fireEvent.change(screen.getByLabelText("题干"), { target: { value: "教师未保存题干" } });
  fireEvent.change(screen.getByLabelText("实验指导"), { target: { value: "教师未保存指导" } });
  fireEvent.change(input, { target: { value: "第1题恰好2个正确答案，同时第1题至少3个正确答案。" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByText("请求失败，请稍后重试。");
  expect(screen.getByLabelText("题干")).toHaveValue("教师未保存题干");
  expect(screen.getByLabelText("题目解析（成绩发布后可见）")).toHaveValue("教师未保存解析");
  expect(screen.getByLabelText("实验指导")).toHaveValue("教师未保存指导");
  expect(screen.getAllByRole("checkbox").map(c => (c as HTMLInputElement).checked)).toEqual([true, false, false, true]);
  client.clear();
});

it("preserves teacher edits made while a replacement request is in flight", async () => {
  let finish!: (value: ReturnType<typeof r12Draft>) => void;
  vi.mocked(labAssessmentApi.suggest).mockResolvedValueOnce(r12Draft("old"))
    .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; }));
  const client = show();
  const input = await screen.findByLabelText("与 AI 对话");
  fireEvent.change(input, { target: { value: "生成4题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "4. 题4-old" });
  fireEvent.change(input, { target: { value: r12Correction } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "正在生成…" });
  fireEvent.change(screen.getByLabelText("题干"), { target: { value: "请求中新增编辑" } });
  finish(r12Draft("new", "replace"));
  await screen.findByText("生成期间表单已修改，已保留你的编辑，请根据当前内容重新生成");
  expect(screen.getByLabelText("题干")).toHaveValue("请求中新增编辑");
  expect(screen.getByRole("button", { name: "4. 题4-old" })).toBeInTheDocument();
  client.clear();
});

it("updates one requested question without replacing the other questions", async () => {
  vi.mocked(labAssessmentApi.suggest).mockResolvedValueOnce(r12Draft("old"))
    .mockResolvedValueOnce({
      ...r12Draft("new"), application_mode: "update", target_index: 1,
      questions: [{ ...r12Draft("new").questions[1]!, title: "仅更新第2题" }],
    });
  const client = show();
  const input = await screen.findByLabelText("与 AI 对话");
  fireEvent.change(input, { target: { value: "生成4题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "4. 题4-old" });
  fireEvent.change(input, { target: { value: "将第2题改为AD，其余保持不变" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "2. 仅更新第2题" });
  const nav = within(screen.getByRole("navigation", { name: "题目列表" }));
  expect(nav.getAllByRole("button")).toHaveLength(4);
  expect(nav.getByRole("button", { name: "1. 题1-old" })).toBeInTheDocument();
  expect(nav.getByRole("button", { name: "3. 题3-old" })).toBeInTheDocument();
  expect(nav.getByRole("button", { name: "4. 题4-old" })).toBeInTheDocument();
  client.clear();
});

it("rejects an append exceeding capacity without partially applying questions", async () => {
  const full = r12Draft("old");
  full.questions = Array.from({ length: 48 }, (_, i) => ({ ...full.questions[0]!, title: `旧题${i}` }));
  vi.mocked(labAssessmentApi.suggest).mockResolvedValueOnce(full)
    .mockResolvedValueOnce(r12Draft("new"));
  const client = show();
  const input = await screen.findByLabelText("与 AI 对话");
  fireEvent.change(input, { target: { value: "生成48题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "48. 旧题47" });
  fireEvent.change(input, { target: { value: "追加4题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByText("追加后超过50题，已保留当前内容，请减少生成数量");
  expect(within(screen.getByRole("navigation", { name: "题目列表" })).getAllByRole("button")).toHaveLength(48);
  client.clear();
});

it("creates manual questions on a page with a teacher template upload", async () => {
  const client = show();
  fireEvent.click(await screen.findByRole("button", { name: "添加单选题" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("题目名称")).toBeInTheDocument();
  expect(screen.getByLabelText("上传报告模板（Word）")).toHaveAttribute("accept", ".docx");
  expect(screen.queryByLabelText("Word 报告要求")).not.toBeInTheDocument();
  client.clear();
});

it("supports more than five questions and carries the conversation into the next request", async () => {
  vi.mocked(labAssessmentApi.suggest).mockResolvedValue({ guidance: "指导", report_requirements: "", questions: Array.from({ length: 8 }, (_, i) => ({ task_type: "SINGLE_CHOICE", title: `排序题${i + 1}`, description: "题干", explanation: "解析", options: [{ id: "A", text: "一" }, { id: "B", text: "二" }], correct_option_ids: ["A"] })) });
  const client = show();
  const input = await screen.findByLabelText("与 AI 对话");
  fireEvent.change(screen.getByLabelText("选择题数量（0 表示不生成）"), { target: { value: "8" } });
  fireEvent.change(input, { target: { value: "生成八道排序选择题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  expect(await screen.findByRole("button", { name: "8. 排序题8" })).toBeInTheDocument();
  fireEvent.change(input, { target: { value: "再补充八道分治题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await waitFor(() => expect(labAssessmentApi.suggest).toHaveBeenCalledTimes(2));
  expect(vi.mocked(labAssessmentApi.suggest).mock.calls[1]?.[3]).toMatchObject({choice_count: 8, programming_count: 0, history: expect.arrayContaining(["生成八道排序选择题"]), existing_titles: expect.arrayContaining(["排序题8"])});
  client.clear();
});

it("normalizes leading zeroes while allowing an empty quantity", async () => {
  const client = show();
  const count = await screen.findByLabelText("编程题数量（0 表示不生成）");
  fireEvent.change(count, { target: { value: "010" } });
  expect(count).toHaveDisplayValue("10");
  fireEvent.change(count, { target: { value: "" } });
  expect(count).toHaveDisplayValue("");
  fireEvent.change(count, { target: { value: "0" } });
  expect(count).toHaveDisplayValue("0");
  client.clear();
});

it("keeps AI multiple choice answers checked and saves the complete answer set", async () => {
  vi.mocked(labAssessmentApi.suggest).mockResolvedValue({
    guidance: "完成排序练习", report_requirements: "", questions: [{
      task_type: "MULTIPLE_CHOICE", title: "稳定排序算法", description: "哪些排序算法稳定？",
      explanation: "本题为多选，插入排序和冒泡排序稳定。",
      options: [{ id: "0", text: "插入排序" }, { id: "1", text: "快速排序" }, { id: "2", text: "冒泡排序" }],
      correct_option_ids: ["0", "2"],
    }],
  });
  vi.mocked(labAssessmentApi.saveDesign).mockResolvedValue({ public_id: "ai-draft", row_version: 1 });
  const client = show();
  fireEvent.change(await screen.findByLabelText("与 AI 对话"), { target: { value: "生成1道多选题" } });
  fireEvent.change(screen.getByLabelText("选择题数量（0 表示不生成）"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  expect(await screen.findByRole("heading", { name: "多选题" })).toBeInTheDocument();
  const answers = screen.getAllByRole("checkbox");
  expect(answers).toHaveLength(3);
  expect(answers[0]).toBeChecked();
  expect(answers[1]).not.toBeChecked();
  expect(answers[2]).toBeChecked();
  expect(screen.getByLabelText("题目解析（成绩发布后可见）")).toHaveValue("本题为多选，插入排序和冒泡排序稳定。");
  fireEvent.click(answers[1]!);
  fireEvent.change(screen.getByLabelText("实验名称"), { target: { value: "排序实验" } });
  fireEvent.change(screen.getByLabelText("截止时间"), { target: { value: "2027-01-01T12:00" } });
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(labAssessmentApi.saveDesign).toHaveBeenCalledWith("course", expect.objectContaining({
    questions: [expect.objectContaining({ task_type: "MULTIPLE_CHOICE", correct_option_ids: ["0", "2", "1"] })],
  }), undefined));
  client.clear();
});

it("restores the chapter and removes a saved report template", async () => {
  vi.mocked(labAssessmentApi.design).mockResolvedValue({
    public_id: "draft", row_version: 3, title: "排序实验", environment_id: null, course_chapter_id: "chapter",
    window_start: "2026-12-01T00:00:00Z", window_end: "2026-12-20T00:00:00Z",
    report_template: { asset_id: "asset", file_name: "实验报告.docx" },
    design: { guidance: "", report_requirements: "", part_maxima: { CHOICE: "0", PROGRAMMING: "0", REPORT: "100" }, questions: [] },
  });
  vi.mocked(labAssessmentApi.saveDesign).mockResolvedValue({ public_id: "draft", row_version: 4 });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><LabDesignDialog courseId="course" publicationId="draft" onClose={() => {}} onSaved={() => {}} /></ToastProvider></QueryClientProvider>);
  expect(await screen.findByText("已保存：实验报告.docx")).toBeInTheDocument();
  expect(await screen.findByRole("option", { name: "排序算法" })).toBeInTheDocument();
  expect(screen.getByLabelText("所属课程章节")).toHaveValue("chapter");
  fireEvent.click(screen.getByRole("button", { name: "删除报告模板" }));
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(labAssessmentApi.saveDesign).toHaveBeenCalledWith("course", expect.objectContaining({ remove_report_template: true }), { id: "draft", version: 3 }));
  expect(vi.mocked(labAssessmentApi.saveDesign).mock.calls[0]?.[1]).toHaveProperty("course_chapter_id", "chapter");
  expect(assessmentPartsApi.uploadTemplate).not.toHaveBeenCalled();
  client.clear();
});

it("allows cancelling a selected file and choosing the same file again", async () => {
  const client = show();
  const input = await screen.findByLabelText("上传报告模板（Word）");
  const file = new File(["test"], "test.docx");
  fireEvent.change(input, { target: { files: [file] } });
  expect(screen.getByText("待保存：test.docx")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "取消选择文件" }));
  expect(screen.queryByText("待保存：test.docx")).not.toBeInTheDocument();
  fireEvent.change(input, { target: { files: [file] } });
  expect(screen.getByText("待保存：test.docx")).toBeInTheDocument();
  client.clear();
});

it("keeps the selected chapter and file when upload fails, then retries the same draft", async () => {
  vi.mocked(labAssessmentApi.saveDesign)
    .mockResolvedValueOnce({ public_id: "new-draft", row_version: 1 })
    .mockResolvedValueOnce({ public_id: "new-draft", row_version: 2 });
  vi.mocked(assessmentPartsApi.uploadTemplate)
    .mockRejectedValueOnce(new Error("上传失败"))
    .mockResolvedValueOnce({ row_version: 3 } as never);
  const client = show();
  await screen.findByRole("option", { name: "排序算法" });
  fireEvent.change(screen.getByLabelText("所属课程章节"), { target: { value: "chapter" } });
  fireEvent.change(screen.getByLabelText("实验名称"), { target: { value: "排序实验" } });
  fireEvent.change(screen.getByLabelText("截止时间"), { target: { value: "2027-01-01T12:00" } });
  const file = new File(["word"], "报告模板.docx");
  fireEvent.change(screen.getByLabelText("上传报告模板（Word）"), { target: { files: [file] } });
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(assessmentPartsApi.uploadTemplate).toHaveBeenCalledTimes(1));
  await waitFor(() => expect(screen.getByRole("button", { name: "保存实验草稿" })).toBeEnabled());
  expect(screen.getByText("待保存：报告模板.docx")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(assessmentPartsApi.uploadTemplate).toHaveBeenCalledTimes(2));
  expect(labAssessmentApi.saveDesign).toHaveBeenLastCalledWith("course", expect.objectContaining({ course_chapter_id: "chapter" }), { id: "new-draft", version: 1 });
  expect(await screen.findByText("已保存：报告模板.docx")).toBeInTheDocument();
  client.clear();
});

it("does not silently discard an attachment when report points are zero", async () => {
  const client = show();
  const input = await screen.findByLabelText("上传报告模板（Word）");
  fireEvent.change(screen.getByLabelText("实验名称"), { target: { value: "排序实验" } });
  fireEvent.change(screen.getByLabelText("截止时间"), { target: { value: "2027-01-01T12:00" } });
  fireEvent.change(input, { target: { files: [new File(["word"], "报告.docx")] } });
  fireEvent.change(screen.getByLabelText("报告满分"), { target: { value: "0" } });
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  expect(await screen.findByText("已选择报告模板，请先设置报告满分")).toBeInTheDocument();
  expect(labAssessmentApi.saveDesign).not.toHaveBeenCalled();
  client.clear();
});


it.each(["update", "replace"] as const)("allows %s at the 50-question limit without treating it as append", async mode => {
  const full = { ...r12Draft("old"), questions: Array.from({ length: 50 }, (_, i) => ({
    ...r12Draft("old").questions[0]!, title: `满额题${i + 1}`,
  })) };
  const replacement = { ...r12Draft("new", "replace"), application_mode: mode,
    target_index: mode === "update" ? 1 : undefined,
    questions: mode === "update" ? [r12Draft("new").questions[1]!] : r12Draft("new").questions,
  };
  vi.mocked(labAssessmentApi.suggest).mockResolvedValueOnce(full).mockResolvedValueOnce(replacement);
  const client = show();
  const input = await screen.findByLabelText("与 AI 对话");
  fireEvent.change(input, { target: { value: "生成50题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "50. 满额题50" });
  fireEvent.change(input, { target: { value: mode === "update" ? "只修改第2题" : "覆盖为4题" } });
  expect(screen.getByRole("button", { name: "生成 AI 草稿" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "2. 题2-new" });
  const nav = within(screen.getByRole("navigation", { name: "题目列表" }));
  expect(nav.getAllByRole("button")).toHaveLength(mode === "update" ? 50 : 4);
  if (mode === "update") expect(nav.getByRole("button", { name: "50. 满额题50" })).toBeVisible();
  client.clear();
});


it("preserves all fields of questions 1, 3 and 4 when the original G10 wording updates question 2", async () => {
  const originals = Array.from({ length: 4 }, (_, i) => ({
    task_type: "MULTIPLE_CHOICE" as const, title: `原题${i + 1}`, description: `题干${i}`,
    explanation: `逐项解析${i}`, options: ["A", "B", "C", "D"].map((letter, n) => ({ id: String(n), text: `${letter}选项${i}` })),
    correct_option_ids: [["0", "1"], ["0", "2"], ["1", "3"], ["0", "1", "2"]][i]!,
  }));
  const changed = { ...originals[1]!, title: "仅第二题更新", description: "新题干", explanation: "新解析", options: ["A", "B", "C", "D"].map((letter, n) => ({ id: String(n), text: `新${letter}` })), correct_option_ids: ["0", "3"] };
  vi.mocked(labAssessmentApi.suggest)
    .mockResolvedValueOnce({ application_mode: "append", target_index: null, guidance: "", report_requirements: "", questions: originals })
    .mockResolvedValueOnce({ application_mode: "update", target_index: 1, guidance: "不应覆盖实验指导", report_requirements: "", questions: [changed] });
  const client = show();
  fireEvent.change(await screen.findByLabelText("实验名称"), { target: { value: "局部更新实验" } });
  fireEvent.change(screen.getByLabelText("与 AI 对话"), { target: { value: "生成4道多选题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "4. 原题4" });
  fireEvent.change(screen.getByLabelText("与 AI 对话"), { target: { value: "明确将第2题更正为正确答案A、D，其余第1、3、4题保持完全不变。请仅重新生成第2题完整题干、四个选项和解析，使A、D正确且B、C错误，保持主题与题型MULTIPLE_CHOICE。" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByRole("button", { name: "2. 仅第二题更新" });
  vi.mocked(labAssessmentApi.suggest).mockRejectedValueOnce(new Error("end of controlled inspection"));
  fireEvent.change(screen.getByLabelText("与 AI 对话"), { target: { value: "检查当前题目" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await waitFor(() => expect(labAssessmentApi.suggest).toHaveBeenCalledTimes(3));
  const preserved = vi.mocked(labAssessmentApi.suggest).mock.calls[2]![3]!.existing_questions;
  expect(preserved).toEqual([originals[0], changed, originals[2], originals[3]]);
  expect(screen.getByLabelText("实验指导")).toHaveValue("");
  expect(vi.mocked(labAssessmentApi.suggest).mock.calls[1]![3]!.existing_questions).toEqual(originals);
  client.clear();
});

it.each([null, -1, 1.5, 4])("rejects an invalid update index %s without applying a partial candidate", async (target) => {
  vi.mocked(labAssessmentApi.suggest).mockResolvedValue({ application_mode: "update", target_index: target, guidance: "wrong", report_requirements: "", questions: [{ task_type: "SINGLE_CHOICE", title: "不应应用", description: "new", options: [{ id: "0", text: "a" }, { id: "1", text: "b" }], correct_option_ids: ["0"], explanation: "new" }] });
  const client = show();
  fireEvent.click(await screen.findByRole("button", { name: "添加单选题" }));
  fireEvent.change(screen.getByLabelText("题目名称"), { target: { value: "保留的题名" } });
  fireEvent.change(screen.getByLabelText("与 AI 对话"), { target: { value: "仅修改第二题" } });
  fireEvent.click(screen.getByRole("button", { name: "生成 AI 草稿" }));
  await screen.findByText("生成结果不符合题目更新范围，当前内容已保留，请重试");
  expect(screen.getByLabelText("题目名称")).toHaveValue("保留的题名");
  expect(screen.queryByRole("button", { name: /不应应用/ })).not.toBeInTheDocument();
  client.clear();
});
