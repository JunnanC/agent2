import { useMutation } from "@tanstack/react-query";
import { assessmentApi } from "@edu/api-client";

export function AnswerExplanation({ taskId, questionId }: { taskId: string; questionId: string }) {
  const explanation = useMutation({ mutationFn: () => assessmentApi.explainAnswer(taskId, questionId) });
  const status = (explanation.error as { status?: number } | null)?.status;
  return <section className="assessment-ai-explanation" aria-label="本题 AI 解析">
    {!explanation.data && <button className="btn sm" type="button" disabled={explanation.isPending}
      onClick={() => explanation.mutate()}>
      {explanation.isPending ? "正在生成…" : explanation.isError ? "重试 AI 解析" : "AI 解析"}
    </button>}
    {explanation.isPending && <p role="status">正在根据本次作答生成解析…</p>}
    {explanation.isError && <p role="alert">{status === 429 ? "请求过于频繁，请稍后再试。" : "AI 解析暂时无法生成，请重试。"}</p>}
    {explanation.data && <div role="status" className="assessment-guidance-text">
      <h3>AI 解析</h3>
      <p>{explanation.data.reason}</p>
      <p><strong>下一步</strong> {explanation.data.next_step}</p>
      <small className="subtle">AI 生成，仅供参考</small>
    </div>}
  </section>;
}
