import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { assessmentPartsApi, labAssessmentApi, teachingApi, type LabEnvironment } from "@edu/api-client";
import { ApiError } from "@edu/auth-client";
import { ToastProvider } from "@edu/ui";
import { LabDesignDialog } from "./lab-design";

vi.mock("@edu/api-client", () => ({
  labAssessmentApi: { environments: vi.fn(), saveEnvironment: vi.fn(), design: vi.fn(), saveDesign: vi.fn(), suggest: vi.fn() },
  assessmentPartsApi: { uploadTemplate: vi.fn() },
  teachingApi: { course: vi.fn(), courseResource: vi.fn() },
}));

let rows: LabEnvironment[];
const resources = {
  adapters: [{ public_id: "runtime", name: "Python 运行时" }],
  images: [{ public_id: "image", name: "Python 3.14" }],
};
const existing: LabEnvironment = {
  public_id: "existing", row_version: 2, name: "原环境", display_name: "原环境 · Python",
  language: "python", runtime_adapter_id: "runtime", image_id: "image", cpu_millicores: 1000,
  memory_mb: 512, usage: { status: "PENDING" }, experiments: [],
};

beforeEach(() => {
  vi.resetAllMocks();
  rows = [];
  vi.mocked(labAssessmentApi.environments).mockImplementation(async () => ({ rows: [...rows], ...resources }));
  vi.mocked(labAssessmentApi.saveEnvironment).mockImplementation(async (_, input) => {
    rows.push({ ...input, public_id: "created", row_version: 1, display_name: `${input.name} · Python`, usage: { status: "PENDING" }, experiments: [] });
    return { public_id: "created" };
  });
  vi.mocked(teachingApi.course).mockResolvedValue({ title: "程序设计" } as never);
  vi.mocked(teachingApi.courseResource).mockResolvedValue({ rows: [{ public_id: "chapter", title: "排序算法" }], total: 1 } as never);
  vi.mocked(labAssessmentApi.design).mockResolvedValue({
    public_id: "draft", row_version: 3, title: "原实验", environment_id: null,
    window_start: "2026-12-13T02:10:11.123Z", window_end: "2027-01-01T04:00:22.456Z",
    design: { guidance: "原指导", report_requirements: "", questions: [], part_maxima: { CHOICE: "0", PROGRAMMING: "0", REPORT: "0" } },
  });
  vi.mocked(labAssessmentApi.saveDesign).mockResolvedValue({ public_id: "draft", row_version: 4 });
  vi.mocked(assessmentPartsApi.uploadTemplate).mockResolvedValue({ row_version: 5 });
});
afterEach(cleanup);

function show(publicationId = "") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const onSaved = vi.fn();
  render(<QueryClientProvider client={client}><ToastProvider><MemoryRouter>
    <LabDesignDialog courseId="course" publicationId={publicationId} onClose={vi.fn()} onSaved={onSaved} />
  </MemoryRouter></ToastProvider></QueryClientProvider>);
  return { client, onSaved };
}

async function openCreation(name = "新环境") {
  fireEvent.click(await screen.findByRole("button", { name: "创建实验环境" }));
  const dialog = within(screen.getByRole("dialog", { name: "创建实验环境" }));
  fireEvent.change(await dialog.findByLabelText("环境名称"), { target: { value: name } });
  return dialog;
}

it.each(["", "draft"])("creates and selects an environment without losing the %s draft, questions or attachment", async (publicationId) => {
  const { client, onSaved } = show(publicationId);
  fireEvent.change(await screen.findByLabelText("实验名称"), { target: { value: "待保存的排序实验" } });
  fireEvent.change(screen.getByLabelText("所属课程章节"), { target: { value: "chapter" } });
  fireEvent.change(screen.getByLabelText("截止时间"), { target: { value: "2027-01-01T12:00" } });
  fireEvent.change(screen.getByLabelText("实验指导"), { target: { value: "保留的实验指导" } });
  fireEvent.change(screen.getByLabelText("编程题满分"), { target: { value: "100" } });
  fireEvent.click(screen.getByRole("button", { name: "添加编程题" }));
  fireEvent.change(screen.getByLabelText("题目名称"), { target: { value: "冒泡排序" } });
  fireEvent.change(screen.getByLabelText("题干"), { target: { value: "保留原题干" } });
  const file = new File(["word"], "排序实验报告.docx");
  fireEvent.change(screen.getByLabelText("上传报告模板（Word）"), { target: { files: [file] } });
  const dialog = await openCreation();
  expect(document.querySelector("form form")).toBeNull();
  expect(dialog.getByLabelText("已启用运行时")).toHaveValue("runtime");
  expect(dialog.getByLabelText("已审批镜像")).toHaveValue("image");
  fireEvent.click(dialog.getByRole("button", { name: "保存环境" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByLabelText("实验环境")).toHaveValue("created");
  expect(screen.getByRole("option", { name: /新环境/ })).toBeInTheDocument();
  expect(screen.getByLabelText("实验名称")).toHaveValue("待保存的排序实验");
  expect(screen.getByLabelText("所属课程章节")).toHaveValue("chapter");
  expect(screen.getByLabelText("题目名称")).toHaveValue("冒泡排序");
  expect(screen.getByLabelText("题干")).toHaveValue("保留原题干");
  expect(screen.getByText("待保存：排序实验报告.docx")).toBeInTheDocument();
  expect(labAssessmentApi.saveDesign).not.toHaveBeenCalled();
  expect(onSaved).not.toHaveBeenCalled();
  expect(labAssessmentApi.saveEnvironment).toHaveBeenCalledExactlyOnceWith("course", {
    name: "新环境", language: "python", runtime_adapter_id: "runtime", image_id: "image", cpu_millicores: 1000, memory_mb: 512,
  }, undefined);
  fireEvent.click(screen.getByRole("button", { name: "保存实验草稿" }));
  await waitFor(() => expect(labAssessmentApi.saveDesign).toHaveBeenCalledWith("course", expect.objectContaining({
    title: "待保存的排序实验", environment_id: "created", course_chapter_id: "chapter", guidance: "保留的实验指导",
    questions: [expect.objectContaining({ title: "冒泡排序", description: "保留原题干" })],
  }), publicationId ? { id: "draft", version: 3 } : undefined));
  await waitFor(() => expect(assessmentPartsApi.uploadTemplate).toHaveBeenCalledWith("course", "draft", file, 4));
  client.clear();
});

it("cancels creation without replacing the existing environment or saving the experiment", async () => {
  rows = [existing];
  const { client } = show();
  fireEvent.change(await screen.findByLabelText("实验环境"), { target: { value: "existing" } });
  fireEvent.change(screen.getByLabelText("实验名称"), { target: { value: "保留实验名称" } });
  const dialog = await openCreation("不会创建");
  fireEvent.click(dialog.getByRole("button", { name: "取消" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("实验环境")).toHaveValue("existing");
  expect(screen.getByLabelText("实验名称")).toHaveValue("保留实验名称");
  expect(labAssessmentApi.saveEnvironment).not.toHaveBeenCalled();
  expect(labAssessmentApi.saveDesign).not.toHaveBeenCalled();
  client.clear();
});

it("preserves both forms on a rejected create and allows retry", async () => {
  vi.mocked(labAssessmentApi.saveEnvironment).mockRejectedValueOnce(new ApiError({
    status: 400, method: "POST", url: "/environments", kind: "validation",
    payload: { code: "VALIDATION_ERROR", message: "环境创建失败", detail: { name: ["环境名称已存在。"] } },
  }));
  const { client } = show();
  fireEvent.change(await screen.findByLabelText("实验名称"), { target: { value: "不能丢失" } });
  const dialog = await openCreation();
  fireEvent.click(dialog.getByRole("button", { name: "保存环境" }));
  expect(await dialog.findByText("环境名称已存在。")).toBeVisible();
  expect(dialog.getByLabelText("环境名称")).toHaveValue("新环境");
  expect(screen.getByLabelText("实验名称")).toHaveValue("不能丢失");
  fireEvent.change(dialog.getByLabelText("环境名称"), { target: { value: "重试环境" } });
  fireEvent.click(dialog.getByRole("button", { name: "保存环境" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByLabelText("实验环境")).toHaveValue("created");
  expect(labAssessmentApi.saveDesign).not.toHaveBeenCalled();
  client.clear();
});

it("locks environment inputs and dismissal while creating and prevents duplicate requests", async () => {
  let finish!: (value: { public_id: string }) => void;
  vi.mocked(labAssessmentApi.saveEnvironment).mockImplementation(() => new Promise(resolve => { finish = resolve; }));
  const { client } = show();
  const dialog = await openCreation();
  fireEvent.click(dialog.getByRole("button", { name: "保存环境" }));
  expect(await dialog.findByRole("button", { name: "保存中…" })).toBeDisabled();
  expect(dialog.getByLabelText("环境名称")).toBeDisabled();
  expect(dialog.getByRole("button", { name: "取消" })).toBeDisabled();
  fireEvent.submit(dialog.getByLabelText("环境名称").closest("form")!);
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.getByRole("dialog")).toBeInTheDocument();
  expect(labAssessmentApi.saveEnvironment).toHaveBeenCalledTimes(1);
  finish({ public_id: "created" });
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(screen.getByLabelText("实验环境")).toHaveValue("created");
  client.clear();
});

it("keeps the new environment and programming language selectable when the list refresh fails", async () => {
  let created = false;
  vi.mocked(labAssessmentApi.environments).mockImplementation(async () => {
    if (created) throw new Error("list refresh failed");
    return { rows: [], ...resources };
  });
  vi.mocked(labAssessmentApi.saveEnvironment).mockImplementation(async () => { created = true; return { public_id: "created" }; });
  const { client } = show();
  fireEvent.change(await screen.findByLabelText("实验名称"), { target: { value: "列表失败也保留" } });
  fireEvent.click(screen.getByRole("button", { name: "添加编程题" }));
  const dialog = await openCreation();
  fireEvent.click(dialog.getByRole("button", { name: "保存环境" }));
  expect(await screen.findByText(/实验环境列表刷新失败/)).toBeInTheDocument();
  expect(screen.getByLabelText("实验名称")).toHaveValue("列表失败也保留");
  expect(screen.getByLabelText("实验环境")).toHaveValue("created");
  expect(screen.getByRole("option", { name: "新环境" })).toBeInTheDocument();
  expect(screen.getByLabelText(/初始代码.*main.py/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "保存实验草稿" })).toBeEnabled();
  client.clear();
});
