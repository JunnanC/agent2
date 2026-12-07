import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { labAssessmentApi, assessmentPartsApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { LabDesignDialog } from "./lab-design";

vi.mock("@edu/api-client", () => ({ labAssessmentApi: {
  environments: vi.fn(async () => ({ rows: [] })), suggest: vi.fn(),
  design: vi.fn(), saveDesign: vi.fn(),
}, teachingApi: { courseResource: vi.fn(async () => ({ rows: [{ public_id: "chapter", title: "排序算法" }], total: 1 })) }, assessmentPartsApi: { uploadTemplate: vi.fn() } }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });

function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider><LabDesignDialog courseId="course" publicationId="" onClose={() => {}} onSaved={() => {}} /></ToastProvider></QueryClientProvider>);
  return client;
}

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
