import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { teachingApi } from "@edu/api-client";
import { ReleasedGradeBoard } from "./released-grade-board";

vi.mock("@edu/api-client", () => ({ teachingApi: {
  releasedGrades: vi.fn(), exportReleasedGrades: vi.fn(),
} }));

const createObjectURL = vi.fn((_blob: Blob) => "blob:grades");
const revokeObjectURL = vi.fn();
let client: QueryClient;
let downloads: { filename: string; href: string }[];

beforeEach(() => {
  vi.resetAllMocks();
  downloads = [];
  createObjectURL.mockReturnValue("blob:grades");
  vi.stubGlobal("URL", class extends URL {
    static createObjectURL = createObjectURL;
    static revokeObjectURL = revokeObjectURL;
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    downloads.push({ filename: this.download, href: this.href });
  });
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", { configurable: true, value(this: HTMLDialogElement) { this.open = true; } });
  Object.defineProperty(HTMLDialogElement.prototype, "close", { configurable: true, value(this: HTMLDialogElement) { this.open = false; } });
  client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  vi.mocked(teachingApi.releasedGrades).mockResolvedValue({
    summary: { failure_rate: 0 },
    experiments: [
      { publication_id: "P1", title: "实验一", expected: 1, completed: 1, percent: 90 },
      { publication_id: "P2", title: "实验二", expected: 1, completed: 1, percent: 80 },
    ], students: [], parts: [], results: [], awaiting_confirmation: [],
  } as never);
  vi.mocked(teachingApi.exportReleasedGrades).mockResolvedValue({
    filename: "class-course-1-grades.xlsx", content_base64: "UEsDBAD/",
  });
});

afterEach(() => {
  cleanup(); client?.clear(); vi.restoreAllMocks(); vi.unstubAllGlobals();
  Reflect.deleteProperty(HTMLDialogElement.prototype, "showModal");
  Reflect.deleteProperty(HTMLDialogElement.prototype, "close");
});

async function openExport() {
  render(<QueryClientProvider client={client}><MemoryRouter>
    <ReleasedGradeBoard courseId="course-1" />
  </MemoryRouter></QueryClientProvider>);
  const button = screen.getByRole("button", { name: "导出成绩" });
  await waitFor(() => expect(button).toBeEnabled());
  fireEvent.click(button);
  return within(screen.getByRole("dialog"));
}

it("downloads decoded Excel bytes with the selected experiment and workbook filename", async () => {
  const dialog = await openExport();
  expect(dialog.getByText(/三个工作表/)).toBeInTheDocument();
  fireEvent.click(dialog.getByRole("checkbox", { name: "实验二" }));
  fireEvent.click(dialog.getByRole("button", { name: "下载 Excel" }));
  await waitFor(() => expect(downloads).toEqual([{ filename: "class-course-1-grades.xlsx", href: "blob:grades" }]));
  expect(teachingApi.exportReleasedGrades).toHaveBeenCalledWith("course-1", ["P1"]);
  const blob = createObjectURL.mock.calls[0]?.[0] as Blob;
  expect(blob.type).toBe("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  const bytes = await new Promise<ArrayBuffer>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.readAsArrayBuffer(blob);
  });
  expect([...new Uint8Array(bytes)]).toEqual([80, 75, 3, 4, 0, 255]);
  await waitFor(() => expect(revokeObjectURL).toHaveBeenCalledWith("blob:grades"));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

it("requires at least one experiment before downloading", async () => {
  const dialog = await openExport();
  for (const checkbox of dialog.getAllByRole("checkbox")) fireEvent.click(checkbox);
  fireEvent.click(dialog.getByRole("button", { name: "下载 Excel" }));
  expect(dialog.getByRole("alert")).toHaveTextContent("请至少选择一个实验");
  expect(teachingApi.exportReleasedGrades).not.toHaveBeenCalled();
  expect(createObjectURL).not.toHaveBeenCalled();
});

it("keeps the export dialog open and displays a failed request", async () => {
  vi.mocked(teachingApi.exportReleasedGrades).mockRejectedValue(new Error("导出失败，请重试"));
  const dialog = await openExport();
  fireEvent.click(dialog.getByRole("button", { name: "下载 Excel" }));
  expect(await dialog.findByRole("alert")).toHaveTextContent("导出失败，请重试");
  expect(createObjectURL).not.toHaveBeenCalled();
  expect(dialog.getByRole("button", { name: "下载 Excel" })).toBeEnabled();
});
