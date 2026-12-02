import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { labAssessmentApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { LabDesignDialog } from "./lab-design";

vi.mock("@edu/api-client", () => ({ labAssessmentApi: {
  environments: vi.fn(async () => ({ rows: [] })), suggest: vi.fn(),
}, assessmentPartsApi: { uploadTemplate: vi.fn() } }));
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
