import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { afterEach, expect, it, vi } from "vitest";
import { assessmentApi } from "@edu/api-client";
import { AnswerExplanation } from "./answer-explanation";
import { readFileSync } from "node:fs";

const assessmentStyles = readFileSync("apps/student-web/src/pages/assessment.css", "utf8");

vi.mock("@edu/api-client", () => ({ assessmentApi: { explainAnswer: vi.fn() } }));

afterEach(() => { cleanup(); vi.clearAllMocks(); });

it("blocks requests and hides a late private response when release permission is revoked", async () => {
  let resolve: (value: Awaited<ReturnType<typeof assessmentApi.explainAnswer>>) => void = () => {};
  vi.mocked(assessmentApi.explainAnswer).mockImplementation(() => new Promise(done => { resolve = done; }));
  const client = new QueryClient();
  const show = (available: boolean) => <QueryClientProvider client={client}>
    <AnswerExplanation taskId="task" questionId="question"
      unavailable={available ? undefined : "答案公开后可查看 AI 解析。"} />
  </QueryClientProvider>;
  const view = render(show(false));
  expect(screen.getByRole("button", { name: "AI 解析" })).toBeDisabled();
  fireEvent.click(screen.getByRole("button", { name: "AI 解析" }));
  expect(assessmentApi.explainAnswer).not.toHaveBeenCalled();
  view.rerender(show(true));
  fireEvent.click(screen.getByRole("button", { name: "AI 解析" }));
  view.rerender(show(false));
  await act(async () => resolve({ reason: "private late explanation", next_step: "private",
    solution_language: "", solution_verified: false, solution_files: [] }));
  expect(screen.queryByText("private late explanation")).not.toBeInTheDocument();
  client.clear();
});

it("keeps the reference source readable inside a review question alongside sample and submitted code", async () => {
  const source = "n = int(input())\nnums = list(map(int, input().split()))\nprint(max(nums), min(nums), f'{sum(nums) / n:.2f}')\n";
  vi.mocked(assessmentApi.explainAnswer).mockResolvedValue({
    reason: "读取列表，计算极值与平均值。", next_step: "检查公开样例。",
    solution_language: "python", solution_verified: false,
    solution_files: [{ path: "main.py", content: source }],
  });
  const client = new QueryClient();
  const styles = document.createElement("style");
  styles.textContent = ":root { --surface-soft: #f9f5ef; --ink: #252b2a; }" + assessmentStyles;
  document.head.append(styles);
  try {
    const view = render(<QueryClientProvider client={client}>
      <article className="assessment-review-question">
        <details open><summary>公开示例</summary><pre>5 1 2.80</pre></details>
        <details open><summary>正式评测结果与代码</summary><pre className="assessment-review-code">print(1)</pre></details>
        <AnswerExplanation taskId="task" questionId="question" />
      </article>
    </QueryClientProvider>);
    fireEvent.click(screen.getByRole("button", { name: "AI 解析" }));
    await screen.findByRole("heading", { name: "AI 生成参考代码 · python" });
    const code = view.container.querySelector(".assessment-ai-solution code")!;
    expect(code.textContent).toBe(source);
    const style = getComputedStyle(code.parentElement!);
    // DOM visibility alone misses near-white text rendered on a near-white background.
    expect(style.color).toBe("rgb(247, 243, 237)");
    expect(style.backgroundColor).toBe("rgb(37, 31, 28)");
    expect(getComputedStyle(view.container.querySelector("details pre")!).backgroundColor).not.toBe("rgb(37, 31, 28)");
  } finally {
    styles.remove();
    client.clear();
  }
});
