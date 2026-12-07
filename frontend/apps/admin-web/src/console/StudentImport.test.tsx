import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { platformApi, type StudentImportPreview } from "@edu/api-client";
import { ApiError } from "@edu/auth-client";
import { StudentImport } from "./StudentImport";
vi.mock("@edu/api-client", () => ({ platformApi: { importStudentFile: vi.fn(), previewStudentFile: vi.fn() } }));

const preview: StudentImportPreview = {
  sheets: [{ index: 0, name: "学生名单" }, { index: 1, name: "空表" }],
  sheet_index: 0, header_row: 3, total_rows: 5, row_count: 2,
  columns: [{ index: 0, label: "学号" }, { index: 1, label: "姓名" }, { index: 2, label: "专业班级" }],
  preview_rows: [{ row_number: 4, values: ["001234", "张三", "软件班"] }],
  suggested_mapping: { student_number: 0, display_name: 1, class_name: 2 },
};
const excel = { filename: "学生账号激活码.xlsx", content_base64: btoa("xlsx-bytes") };
let click: ReturnType<typeof vi.spyOn>;
let downloads: { filename: string; href: string }[];
beforeEach(() => {
  vi.mocked(platformApi.previewStudentFile).mockResolvedValue(preview);
  vi.mocked(platformApi.importStudentFile).mockReset();
  downloads = [];
  Object.defineProperty(URL, "createObjectURL", { configurable: true, value: vi.fn(() => "blob:excel") });
  Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: vi.fn() });
  click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push({ filename: this.download, href: this.href });
  });
});
afterEach(() => { cleanup(); vi.clearAllMocks(); click.mockRestore(); });
async function upload() {
  render(<StudentImport onComplete={vi.fn()} />);
  fireEvent.click(screen.getByText("按文件批量创建学生账号"));
  const file = new File(["workbook"], "学生信息登记表.xlsx");
  fireEvent.change(screen.getByLabelText("学生名单文件"), { target: { files: [file] } });
  await screen.findByLabelText("学生学号映射");
  return file;
}
const submit = () => screen.getByRole("button", { name: "创建账号并下载激活码" });

it("previews title rows, maps columns and automatically downloads activation Excel after creation", async () => {
  vi.mocked(platformApi.importStudentFile).mockResolvedValue({ rows: [
    { row_number: 4, student_number: "001234", display_name: "张三", status: "CREATED", activation_code: "student.code" },
    { row_number: 5, student_number: "001234", status: "FAILED", error: "duplicate_identifier" },
  ], activation_excel: excel });
  const file = await upload();
  expect(screen.getByLabelText("表头行")).toHaveValue("3");
  expect(screen.getByLabelText("学生学号映射")).toHaveValue("0");
  expect(screen.getByText("软件班")).toBeInTheDocument();
  expect(screen.queryByLabelText("统一初始密码")).not.toBeInTheDocument();
  fireEvent.click(submit());
  await screen.findByRole("button", { name: "重新下载激活码 Excel" });
  expect(platformApi.importStudentFile).toHaveBeenCalledWith(file, {
    sheet_index: 0, header_row: 3, column_mapping: { student_number: 0, display_name: 1, class_name: 2 },
  }, expect.any(String));
  expect(downloads.map((entry) => entry.filename)).toEqual([excel.filename]);
  expect(screen.getByText("待激活，激活码已生成")).toBeInTheDocument();
  expect(screen.getByText("学号或用户名已存在，未修改原账号")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "重新下载激活码 Excel" }));
  expect(downloads).toHaveLength(2);
});

it("requires both mappings and prevents assigning two fields to the same column", async () => {
  await upload();
  fireEvent.change(screen.getByLabelText("学生姓名映射"), { target: { value: "0" } });
  expect(submit()).toBeDisabled();
  expect(screen.getByRole("alert")).toHaveTextContent("不同学生字段不能映射到同一列");
  fireEvent.change(screen.getByLabelText("学生姓名映射"), { target: { value: "" } });
  expect(submit()).toBeDisabled();
  fireEvent.change(screen.getByLabelText("学生姓名映射"), { target: { value: "1" } });
  fireEvent.change(screen.getByLabelText("专业班级映射"), { target: { value: "" } });
  expect(submit()).toBeEnabled();
});

it("keeps the key after a lost response and changes it when the mapping is edited", async () => {
  vi.mocked(platformApi.importStudentFile).mockRejectedValue(new Error("连接中断"));
  await upload();
  fireEvent.click(submit());
  await screen.findByRole("alert");
  fireEvent.click(submit());
  await screen.findByRole("alert");
  fireEvent.change(screen.getByLabelText("专业班级映射"), { target: { value: "" } });
  fireEvent.click(submit());
  await screen.findByRole("alert");
  const calls = vi.mocked(platformApi.importStudentFile).mock.calls;
  expect(calls[0]?.[2]).toBe(calls[1]?.[2]);
  expect(calls[1]?.[2]).not.toBe(calls[2]?.[2]);
});

it("allows selecting an empty worksheet and changing the header row", async () => {
  await upload();
  fireEvent.change(screen.getByLabelText("表头行"), { target: { value: "2" } });
  await waitFor(() => expect(platformApi.previewStudentFile).toHaveBeenLastCalledWith(expect.any(File), 0, 2));
  await screen.findByLabelText("学生学号映射");
  vi.mocked(platformApi.previewStudentFile).mockResolvedValue({ ...preview, sheet_index: 1,
    total_rows: 0, header_row: 1, row_count: 0, columns: [], preview_rows: [], suggested_mapping: {} });
  fireEvent.change(screen.getByLabelText("工作表"), { target: { value: "1" } });
  await screen.findByText(/当前工作表的表头之后没有学生数据/);
  expect(submit()).toBeDisabled();
  expect(screen.getByLabelText("工作表")).toBeEnabled();
});

it("shows actionable preview errors and allows retrying without creating accounts", async () => {
  vi.mocked(platformApi.previewStudentFile).mockRejectedValueOnce(new ApiError({
    status: 400, url: "", method: "POST", kind: "validation",
    payload: { code: "VALIDATION_ERROR", message: "请求校验失败", detail: { file: ["无法读取 Excel，请上传有效的 .xlsx 文件"] } },
  }));
  render(<StudentImport onComplete={vi.fn()} />);
  fireEvent.click(screen.getByText("按文件批量创建学生账号"));
  fireEvent.change(screen.getByLabelText("学生名单文件"), { target: { files: [new File(["bad"], "bad.xlsx")] } });
  expect(await screen.findByRole("alert")).toHaveTextContent("无法读取 Excel");
  expect(submit()).toBeDisabled();
  expect(platformApi.importStudentFile).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "重新读取文件" }));
  await screen.findByLabelText("学生学号映射");
  expect(submit()).toBeEnabled();
});

it("rejects invalid replacement files and enforces upload size", async () => {
  await upload();
  fireEvent.change(screen.getByLabelText("学生名单文件"), { target: { files: [new File(["bad"], "students.xls")] } });
  expect(screen.getByRole("alert")).toHaveTextContent("请选择 .xlsx 或 .csv 文件");
  expect(submit()).toBeDisabled();
  fireEvent.change(screen.getByLabelText("学生名单文件"), { target: { files: [new File(["x".repeat(1024 * 1024 + 1)], "large.csv")] } });
  expect(screen.getByRole("alert")).toHaveTextContent("文件不能超过 1 MiB");
});

it("preserves successful results and provides a retry download if automatic download fails", async () => {
  Object.defineProperty(URL, "createObjectURL", { configurable: true, value: vi.fn(() => { throw new Error("download"); }) });
  vi.mocked(platformApi.importStudentFile).mockResolvedValue({ rows: [
    { row_number: 4, student_number: "001234", status: "CREATED", activation_code: "student.code" },
  ], activation_excel: excel });
  await upload();
  fireEvent.click(submit());
  expect(await screen.findByRole("alert")).toHaveTextContent("账号已创建，自动下载失败");
  expect(screen.getByRole("button", { name: "重新下载激活码 Excel" })).toBeInTheDocument();
  expect(submit()).toBeDisabled();
});

it("does not offer activation downloads when every row failed", async () => {
  vi.mocked(platformApi.importStudentFile).mockResolvedValue({ rows: [
    { row_number: 4, student_number: "001234", status: "FAILED", error: "duplicate_identifier" },
  ], activation_excel: null });
  await upload();
  fireEvent.click(submit());
  await screen.findByText("学号或用户名已存在，未修改原账号");
  expect(downloads).toHaveLength(0);
  expect(screen.queryByRole("button", { name: "重新下载激活码 Excel" })).not.toBeInTheDocument();
});
