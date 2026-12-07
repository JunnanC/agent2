import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { assessmentPartsApi } from "@edu/api-client";
import { ToastProvider } from "@edu/ui";
import { AssessmentReportReview } from "./assessment-report-review";

vi.mock("@edu/api-client", async original => ({
  ...await original<typeof import("@edu/api-client")>(),
  assessmentPartsApi: { reports: vi.fn(), report: vi.fn(), parts: vi.fn() },
}));
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it.each(["READY", "FAILED", "RUNNING", ""])("发布后列表和详情以发布状态为准（AI=%s）", async reviewStatus => {
  const releasedAt = "2026-12-07T10:00:00Z";
  const report = {
    kind: "REPORT", status: "GRADED", score: "35", max_score: "40", score_cap: 40,
    attachment: { asset_id: "asset", file_name: "报告.docx" },
    review_status: reviewStatus, released_at: releasedAt, signer: "教师",
  };
  vi.mocked(assessmentPartsApi.reports).mockResolvedValue([{
    task_id: "task", student_name: "学生", title: "实验", status: "GRADED",
    submitted_at: releasedAt, review_status: reviewStatus, released_at: releasedAt,
  }]);
  vi.mocked(assessmentPartsApi.parts).mockResolvedValue({ parts: [report], redo_available: false } as never);
  vi.mocked(assessmentPartsApi.report).mockResolvedValue(report as never);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider>
    <AssessmentReportReview courseId="course" publicationId="pub" initialTaskId="task" direct />
  </ToastProvider></QueryClientProvider>);
  expect(await screen.findByText(/已发布 · 教师/)).toBeInTheDocument();
  expect(within(screen.getByRole("complementary", { name: "报告列表" })).getByText(/已发布/)).toBeInTheDocument();
  expect(screen.queryByText(/AI 建议待确认|AI 批阅失败|AI 批阅中/)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "保存评分" })).not.toBeInTheDocument();
  client.clear();
});

it("未发布的 AI 建议继续等待教师确认", async () => {
  vi.mocked(assessmentPartsApi.reports).mockResolvedValue([{
    task_id: "task", student_name: "学生", title: "实验", status: "SUBMITTED",
    submitted_at: "2026-12-07T10:00:00Z", review_status: "READY", released_at: null,
  }]);
  vi.mocked(assessmentPartsApi.parts).mockResolvedValue({ parts: [], redo_available: false });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(<QueryClientProvider client={client}><ToastProvider>
    <AssessmentReportReview courseId="course" publicationId="pub" initialTaskId="task" direct />
  </ToastProvider></QueryClientProvider>);
  expect(await screen.findByText(/AI 建议待确认/)).toBeInTheDocument();
  expect(screen.queryByText(/已发布/)).not.toBeInTheDocument();
  client.clear();
});
