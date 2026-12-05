import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { platformApi } from "@edu/api-client";
import { ApiError } from "@edu/auth-client";
import { StudentImport } from "./StudentImport";
vi.mock("@edu/api-client", () => ({ platformApi: { importStudentFile: vi.fn() } }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });
it("retries the same batch key after a lost response and displays per-row outcomes without credentials", async () => {
  const done = vi.fn();
  const csv = "学生学号,学生姓名\n2026001,学生";
  const file = new File([csv], "students.csv", { type: "text/csv" });
  vi.mocked(platformApi.importStudentFile).mockRejectedValueOnce(new Error("连接中断"));
  vi.mocked(platformApi.importStudentFile).mockResolvedValueOnce({ rows: [
    { row_number: 2, student_number: "2026001", status: "CREATED", user_id: "student" },
    { row_number: 3, student_number: "2026001", status: "FAILED", error: "duplicate_identifier" },
  ] });
  render(<StudentImport onComplete={done} />);
  fireEvent.click(screen.getByText("按文件批量创建学生账号"));
  fireEvent.change(screen.getByLabelText("学生名单文件"), { target: { files: [file] } });
  fireEvent.change(screen.getByLabelText("统一初始密码"), { target: { value: "Secret-2026!abc" } });
  fireEvent.click(screen.getByRole("button", { name: "创建学生账号" }));
  await screen.findByRole("alert");
  fireEvent.click(screen.getByRole("button", { name: "创建学生账号" }));
  await waitFor(() => expect(done).toHaveBeenCalledOnce());
  expect(platformApi.importStudentFile).toHaveBeenNthCalledWith(2, file, "Secret-2026!abc", vi.mocked(platformApi.importStudentFile).mock.calls[0]?.[2]);
  expect(screen.getByText((_content, element) => element?.tagName === "P" && (element.textContent ?? "").includes("已创建 1 个账号"))).toBeInTheDocument();
  expect(screen.getByText("学号或用户名已存在，未修改原账号")).toBeInTheDocument();
  expect(screen.getByLabelText("统一初始密码")).toHaveValue("");
  expect(screen.queryByText(/Secret-2026/)).not.toBeInTheDocument();
});

it("requires a valid password, rejects invalid replacements and resets the batch key on edits", async () => {
  vi.mocked(platformApi.importStudentFile).mockRejectedValue(new Error("连接中断"));
  render(<StudentImport onComplete={vi.fn()} />);
  fireEvent.click(screen.getByText("按文件批量创建学生账号"));
  const input = screen.getByLabelText("学生名单文件");
  const password = screen.getByLabelText("统一初始密码");
  const submit = screen.getByRole("button", { name: "创建学生账号" });
  const file = new File(["sheet"], "students.xlsx");
  fireEvent.change(input, { target: { files: [file] } });
  expect(submit).toBeDisabled();
  fireEvent.change(password, { target: { value: "short" } });
  expect(submit).toBeDisabled();
  fireEvent.change(password, { target: { value: "Secret-2026!abc" } });
  fireEvent.click(submit);
  await screen.findByRole("alert");
  fireEvent.change(password, { target: { value: "Another-2026!abc" } });
  fireEvent.click(submit);
  await screen.findByRole("alert");
  const calls = vi.mocked(platformApi.importStudentFile).mock.calls;
  expect(calls[0]?.[2]).not.toBe(calls[1]?.[2]);
  fireEvent.change(input, { target: { files: [new File(["bad"], "students.xls")] } });
  expect(screen.getByRole("alert")).toHaveTextContent("请选择 .xlsx 或 .csv 文件");
  expect(submit).toBeDisabled();
  fireEvent.change(input, { target: { files: [new File(["x".repeat(1024 * 1024 + 1)], "large.csv")] } });
  expect(screen.getByRole("alert")).toHaveTextContent("文件不能超过 1 MiB");
});

it("shows the backend's actionable file validation message", async () => {
  vi.mocked(platformApi.importStudentFile).mockRejectedValue(new ApiError({
    status: 400, url: "", method: "POST", kind: "validation",
    payload: { code: "VALIDATION_ERROR", message: "请求校验失败", detail: { csv: ["表头须为学生学号、学生姓名"] } },
  }));
  render(<StudentImport onComplete={vi.fn()} />);
  fireEvent.click(screen.getByText("按文件批量创建学生账号"));
  fireEvent.change(screen.getByLabelText("学生名单文件"), { target: { files: [new File(["wrong"], "students.csv")] } });
  fireEvent.change(screen.getByLabelText("统一初始密码"), { target: { value: "Secret-2026!abc" } });
  fireEvent.click(screen.getByRole("button", { name: "创建学生账号" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("表头须为学生学号、学生姓名");
});

it("downloads a UTF-8 CSV template containing only student number and name", async () => {
  const create = vi.fn((_blob: Blob) => "blob:template");
  const revoke = vi.fn();
  Object.defineProperty(URL, "createObjectURL", { configurable: true, value: create });
  Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revoke });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  render(<StudentImport onComplete={vi.fn()} />);
  fireEvent.click(screen.getByText("按文件批量创建学生账号"));
  fireEvent.click(screen.getByRole("button", { name: "下载导入模板" }));
  const blob = create.mock.calls[0]?.[0] as unknown as Blob;
  const text = await new Promise<string>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.readAsText(blob);
  });
  expect(text.replace(/^\ufeff/, "")).toBe("学生学号,学生姓名\r\n");
  expect(revoke).toHaveBeenCalledWith("blob:template");
  click.mockRestore();
});
