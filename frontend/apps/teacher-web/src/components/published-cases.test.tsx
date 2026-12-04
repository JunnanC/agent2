import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { labAssessmentApi } from "@edu/api-client";
import { PublishedCases } from "./published-cases";

vi.mock("@edu/api-client", () => ({ labAssessmentApi: { design: vi.fn() } }));
afterEach(cleanup);

it("loads the published teacher design on demand and numbers hidden cases after public samples", async () => {
  vi.mocked(labAssessmentApi.design).mockResolvedValue({ design: { questions: [{
    task_type: "PROGRAMMING", title: "求和", question_spec: { samples: [{ input: "1 2", output: "3" }] },
    marking_spec: { hidden_cases: [{ input: "-1 1", output: "0" }] },
  }] } } as never);
  const client = new QueryClient();
  render(<QueryClientProvider client={client}><PublishedCases courseId="course" publicationId="published" /></QueryClientProvider>);
  expect(labAssessmentApi.design).not.toHaveBeenCalled();
  fireEvent.click(screen.getByRole("button", { name: "查看测试用例" }));
  expect(await screen.findByText("用例 2 · 隐藏用例")).toBeInTheDocument();
  expect(labAssessmentApi.design).toHaveBeenCalledWith("course", "published");
  fireEvent.click(screen.getByText("用例 2 · 隐藏用例"));
  expect(screen.getByText("-1 1")).toBeVisible();
  expect(screen.getByText("0")).toBeVisible();
  client.clear();
});
