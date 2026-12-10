import { useId, useState, type ReactNode } from "react";
import { useMutation } from "@tanstack/react-query";
import { assessmentApi } from "@edu/api-client";

export function AnswerExplanation({ taskId, questionId, heading, unavailable, children }: {
  taskId: string; questionId: string; heading?: ReactNode; unavailable?: string; children?: ReactNode;
}) {
  const explanation = useMutation({ mutationFn: () => assessmentApi.explainAnswer(taskId, questionId) });
  const [collapsed, setCollapsed] = useState(false);
  const resultId = useId();
  const status = (explanation.error as { status?: number } | null)?.status;
  const action = (heading || !explanation.data) && <button className="btn sm" type="button"
    disabled={Boolean(unavailable) || explanation.isPending}
    aria-controls={heading && explanation.data ? resultId : undefined}
    aria-expanded={heading && explanation.data ? !collapsed : undefined}
    onClick={() => {
      if (explanation.data) setCollapsed(!collapsed);
      else explanation.mutate();
    }}>
    {explanation.isPending ? "正在生成…" : explanation.isError ? "重试 AI 解析"
      : explanation.data ? (collapsed ? "AI 解析" : "收起解析") : "AI 解析"}
  </button>;
  return <section className={heading ? "experiment-question-answer" : "assessment-ai-explanation"} aria-label="本题 AI 解析">
    {heading ? <div className="experiment-dialog-row">{heading}{action}</div> : action}
    {children}
    {unavailable && <p className="subtle">{unavailable}</p>}
    {explanation.isPending && <p role="status">正在生成题目解析…</p>}
    {explanation.isError && <p role="alert">{status === 429 ? "请求过于频繁，请稍后再试。" : "AI 解析暂时无法生成，请重试。"}</p>}
    {!unavailable && explanation.data && <div id={resultId} hidden={collapsed} role="status"
      className={heading ? "assessment-ai-explanation assessment-guidance-text" : "assessment-guidance-text"}>
      <h3>AI 解析</h3>
      <p>{explanation.data.reason}</p>
      {explanation.data.solution_files.length > 0 && <div className="assessment-ai-solution">
        <h4>{explanation.data.solution_verified ? "标准参考代码" : "AI 生成参考代码"} · {explanation.data.solution_language}</h4>
        {explanation.data.solution_files.map((file) => <section key={file.path}>
          <strong>{file.path}</strong>
          <pre><code>{file.content}</code></pre>
        </section>)}
      </div>}
      <p><strong>下一步</strong> {explanation.data.next_step}</p>
      <small className="subtle">{explanation.data.solution_verified
        ? "参考代码已通过题目预检，解析文字由 AI 生成。"
        : "AI 生成，仅供参考。"}</small>
    </div>}
  </section>;
}
