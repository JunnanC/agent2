import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { teachingAgentApi, type TeachingAgentProfile } from "@edu/api-client";
import { CourseAgentSettings } from "./course-agent-settings";

vi.mock("@edu/api-client", () => ({ teachingAgentApi: {
  profiles: vi.fn(), options: vi.fn(), create: vi.fn(), evaluate: vi.fn(), action: vi.fn(), evaluation: vi.fn(),
} }));
afterEach(() => { cleanup(); vi.resetAllMocks(); });
const profile: TeachingAgentProfile = { public_id: "p1", course_id: "c", version_no: 1, row_version: 1,
  status: "DRAFT", modes: ["KNOWLEDGE_QA", "CODE_ASSIST"], model_route: "route", last_eval_run_id: null };
function show() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><CourseAgentSettings courseId="c" /></QueryClientProvider>);
  return client;
}
it("saves, checks and opens a course assistant then allows retiring it", async () => {
  let rows: TeachingAgentProfile[] = [];
  vi.mocked(teachingAgentApi.profiles).mockImplementation(async () => rows);
  vi.mocked(teachingAgentApi.options).mockResolvedValue({ model_routes: [
    { public_id: "route", key: "approved", provider: "OPENAI_COMPATIBLE", model_name: "deepseek-flash" },
    { public_id: "duplicate", key: "platform-configured-ai", provider: "DEEPSEEK", model_name: "deepseek-flash" },
    { public_id: "other", key: "other", provider: "OPENAI", model_name: "other-model" },
  ] });
  vi.mocked(teachingAgentApi.create).mockImplementation(async () => { rows = [profile]; return profile; });
  vi.mocked(teachingAgentApi.evaluate).mockImplementation(async () => {
    rows = [{ ...profile, status: "EVALUATING", row_version: 2, evaluation_run_ids: ["eval"] }];
    return { profile: rows[0]!, eval_runs: [{ public_id: "eval", status: "PASSED", passed: true, profile_id: "p1" }] };
  });
  vi.mocked(teachingAgentApi.evaluation).mockResolvedValue({ public_id: "eval", status: "PASSED", passed: true, profile_id: "p1" });
  vi.mocked(teachingAgentApi.action).mockImplementation(async (_course, previous, action) => {
    rows = [{ ...previous, status: action === "activate" ? "ACTIVE" : "RETIRED", row_version: previous.row_version + 1 }];
    return rows[0]!;
  });
  const client = show();
  expect(await screen.findAllByRole("option", { name: "deepseek-flash" })).toHaveLength(1);
  expect(screen.getByRole("option", { name: "other-model" })).toBeInTheDocument();
  fireEvent.click(await screen.findByRole("button", { name: "保存助手配置" }));
  await waitFor(() => expect(teachingAgentApi.create).toHaveBeenCalledWith("c", expect.objectContaining({ model_route: "route", modes: expect.arrayContaining(["KNOWLEDGE_QA", "CODE_ASSIST"]) }), expect.any(String)));
  fireEvent.click(await screen.findByRole("button", { name: "检查配置" }));
  const activate = await screen.findByRole("button", { name: "开启学生助手" });
  await waitFor(() => expect(activate).toBeEnabled());
  fireEvent.click(activate);
  expect(await screen.findByText("已开放 · 配置版本 1")).toBeVisible();
  expect(teachingAgentApi.action).toHaveBeenCalledWith("c", expect.objectContaining({ row_version: 2 }), "activate", expect.any(String));
  fireEvent.click(screen.getByRole("button", { name: "停用学生助手" }));
  expect(await screen.findByText("学生助手已停用。")).toBeVisible();
  client.clear();
});
it("does not open a failed configuration after reopening the dialog", async () => {
  vi.mocked(teachingAgentApi.profiles).mockResolvedValue([{ ...profile, status: "EVALUATING", evaluation_run_ids: ["one", "two"] }]);
  vi.mocked(teachingAgentApi.options).mockResolvedValue({ model_routes: [] });
  vi.mocked(teachingAgentApi.evaluation).mockImplementation(async (_course, id) => ({ public_id: id, status: id === "one" ? "PASSED" : "FAILED", passed: id === "one", profile_id: "p1" }));
  const client = show();
  expect(await screen.findByText("检查未通过，请创建新配置。")).toBeVisible();
  expect(screen.getByRole("button", { name: "开启学生助手" })).toBeDisabled();
  expect(teachingAgentApi.action).not.toHaveBeenCalled();
  client.clear();
});
it("explains when no genuine model is configured instead of offering local canned replies", async () => {
  vi.mocked(teachingAgentApi.profiles).mockResolvedValue([]);
  vi.mocked(teachingAgentApi.options).mockResolvedValue({ model_routes: [{ public_id: "local", key: "local", provider: "LOCAL", model_name: "rule-based" }] });
  const client = show();
  expect(await screen.findByText(/暂无可用 AI 模型/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "保存助手配置" })).not.toBeInTheDocument();
  client.clear();
});
