import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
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

it("keeps editing and copying available in the original environment manager", async () => {
  const existing = { public_id: "env", row_version: 4, name: "原环境", display_name: "原环境 · Python", language: "python" as const,
    runtime_adapter_id: "runtime", image_id: "image", cpu_millicores: 1000, memory_mb: 512, usage: { status: "PENDING" as const }, experiments: [] };
  vi.mocked(teachingApi.course).mockResolvedValue({ title: "测试课程" } as never);
  vi.mocked(labAssessmentApi.environments).mockResolvedValue({ rows: [existing], adapters: [{ public_id: "runtime", name: "Docker" }], images: [{ public_id: "image", name: "Python" }] });
  vi.mocked(labAssessmentApi.saveEnvironment).mockResolvedValue({ public_id: "env" });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><LabEnvironments courseId="course" onClose={vi.fn()} /></QueryClientProvider>);
  fireEvent.click(await screen.findByRole("button", { name: "编辑" }));
  fireEvent.change(screen.getByLabelText("环境名称"), { target: { value: "更新环境" } });
  fireEvent.click(screen.getByRole("button", { name: "保存环境" }));
  await waitFor(() => expect(labAssessmentApi.saveEnvironment).toHaveBeenCalledWith("course", expect.objectContaining({ name: "更新环境" }), existing));
  await waitFor(() => expect(screen.queryByLabelText("环境名称")).not.toBeInTheDocument());
  fireEvent.click(screen.getByRole("button", { name: "复制" }));
  expect(screen.getByLabelText("环境名称")).toHaveValue("原环境 副本");
  fireEvent.click(screen.getByRole("button", { name: "保存环境" }));
  await waitFor(() => expect(labAssessmentApi.saveEnvironment).toHaveBeenLastCalledWith("course", expect.objectContaining({ name: "原环境 副本" }), undefined));
  client.clear();
});

it("allows cancellation and validates missing resources in direct creation mode", async () => {
  vi.mocked(teachingApi.course).mockResolvedValue({ title: "测试课程" } as never);
  vi.mocked(labAssessmentApi.environments).mockResolvedValue({ rows: [], adapters: [], images: [] });
  const close = vi.fn();
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><LabEnvironments courseId="course" createOnly onClose={close} /></QueryClientProvider>);
  expect(screen.getByRole("button", { name: "取消" })).toBeEnabled();
  await screen.findByLabelText("环境名称");
  expect(screen.queryByRole("table")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "保存环境" }));
  expect(await screen.findByText("请选择已启用运行时。")).toBeVisible();
  expect(screen.getByText("请选择已审批镜像。")).toBeVisible();
  expect(labAssessmentApi.saveEnvironment).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  expect(close).toHaveBeenCalledTimes(1);
  client.clear();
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
