import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { labAssessmentApi, teachingApi } from "@edu/api-client";
import { LabEnvironments } from "./lab-environments";
import { validateLabEnvironment } from "./lab-environment-validation";

vi.mock("@edu/api-client", () => ({ labAssessmentApi: { environments: vi.fn(), saveEnvironment: vi.fn() }, teachingApi: { course: vi.fn() } }));
vi.mock("react-router-dom", () => ({ Link: ({ children }: { children: unknown }) => children }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it("returns explicit field messages for invalid resource values", () => {
  expect(validateLabEnvironment({ name: "", language: "python", runtime_adapter_id: "", image_id: "", cpu_millicores: 0, memory_mb: 99999 })).toEqual({
    name: "环境名称不能为空。", runtime_adapter_id: "请选择已启用运行时。", image_id: "请选择已审批镜像。",
    cpu_millicores: "CPU 必须是 100–8000 之间的整数（毫核）。", memory_mb: "内存必须是 64–16384 之间的整数（MiB）。",
  });
});

it("shows field-level errors and does not submit invalid environment", async () => {
  vi.mocked(teachingApi.course).mockResolvedValue({ title: "测试课程" } as never);
  vi.mocked(labAssessmentApi.environments).mockResolvedValue({ rows: [], adapters: [], images: [] });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><LabEnvironments courseId="course" onClose={vi.fn()} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "新建环境" }));
  fireEvent.change(screen.getByLabelText("环境名称"), { target: { value: "" } });
  fireEvent.change(screen.getByLabelText("CPU（毫核）"), { target: { value: "0" } });
  fireEvent.change(screen.getByLabelText("内存（MiB）"), { target: { value: "1" } });
  fireEvent.click(screen.getByRole("button", { name: "保存环境" }));
  expect(await screen.findByText("环境名称不能为空。")).toBeVisible();
  expect(screen.getByText("CPU 必须是 100–8000 之间的整数（毫核）。")).toBeVisible();
  expect(screen.getByText("内存必须是 64–16384 之间的整数（MiB）。")).toBeVisible();
  expect(labAssessmentApi.saveEnvironment).not.toHaveBeenCalled();
  client.clear();
});
