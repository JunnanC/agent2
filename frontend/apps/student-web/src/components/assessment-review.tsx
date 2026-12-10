import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { assessmentApi, labAssessmentApi, type Assessment } from "@edu/api-client";
import { groupAssessmentQuestions } from "@/lib/assessment-questions";
import { AttachmentReport } from "./attachment-report";
import { AnswerExplanation } from "./answer-explanation";
import { ReviewQuestionContent } from "./review-question-content";
import "@/pages/assessment.css";

const verdicts: Record<string, string> = {
  PASSED: "已通过", FAILED: "未通过全部用例", COMPILE_ERROR: "编译未通过", BELOW_FULL_SCORE: "未获满分",
};
const partLabels = { CHOICE: "选择题", PROGRAMMING: "编程题", REPORT: "实验报告" };

function ReviewCode({ taskId, questionId }: { taskId: string; questionId: string }) {
  const [open, setOpen] = useState(false);
  const code = useQuery({
    queryKey: ["assessment-review-code", taskId, questionId],
    queryFn: () => assessmentApi.reviewCode(taskId, questionId),
    enabled: open,
  });
  const result = code.data;
  return <details onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>正式评测结果与代码</summary>
    {open && code.isPending && <p role="status">正在读取正式评测记录…</p>}
    {code.isError && <p role="alert">评测记录暂时不可用。<button type="button" className="btn sm" onClick={() => void code.refetch()}>重试</button></p>}
    {result && <>
      <p>{verdicts[result.verdict] ?? "已评测"}
        {result.score != null && ` · ${result.score} / ${result.max_score} 分`}
        {Boolean(result.total_cases) && ` · 通过 ${result.passed_cases} / ${result.total_cases} 个用例`}
      </p>
      {result.files ? Object.entries(result.files).map(([path, source]) => <div key={path}>
        <p>{path} · {result.language}</p><pre className="assessment-review-code">{source}</pre>
      </div>) : <p>原提交代码暂时不可用。</p>}
    </>}
  </details>;
}

export function AssessmentReview({ taskId, data }: { taskId: string; data: Assessment }) {
  const history = useQuery({
    queryKey: ["assessment-history", taskId], queryFn: () => assessmentApi.history(taskId),
  });
  const grade = useQuery({
    queryKey: ["published-experiment-grade", taskId], queryFn: () => labAssessmentApi.publishedGrade(taskId),
    enabled: Boolean(data.grades_published_at),
  });
  const choice = history.data?.find((row) => row.kind === "CHOICE" && row.is_current);
  const report = history.data?.find((row) => row.kind === "PROGRAMMING" && row.is_current && row.report);
  const choiceSection = data.sections.find((section) => section.kind === "CHOICE");
  return <section className="assessment-review" aria-label="实验答卷">
    <header className="panel">
      <h2>实验答卷</h2>
      <p className="subtle">已截止 · 只读{grade.data && ` · 总分 ${grade.data.score} / ${grade.data.max_score}`}</p>
      {data.direct_assessment && !data.grades_published_at && <p>成绩待教师发布，可使用 AI 解析学习题目。</p>}
      {(data.parts?.length ? data.parts : data.sections).map((part) => <p key={part.kind}>
        {partLabels[part.kind]}：{part.score != null ? `${part.score} / ${part.max_score ?? "—"} 分`
          : part.status === "NOT_SUBMITTED" ? "未提交" : "成绩待公布"}
      </p>)}
    </header>
    {data.guidance && <details className="panel"><summary>实验指导</summary><p className="assessment-guidance-text">{data.guidance}</p></details>}
    {history.isError && <p role="alert">无法读取提交记录。<button type="button" className="btn sm" onClick={() => void history.refetch()}>重试</button></p>}
    {groupAssessmentQuestions(data.questions).map(group => <section className="assessment-review-group" aria-label={group.label} key={group.kind}>
      <h2>{group.label}（{group.questions.length} 题）</h2>
      <div className="assessment-review-questions">
        {group.questions.map((question, index) => {
          const answer = choice?.answers.find((item) => item.question_id === question.id);
          const score = choiceSection?.questions?.find((item) => item.id === question.id);
          const programming = question.task_type === "PROGRAMMING";
          return <article className="panel assessment-review-question" key={question.id}>
            <h3>{index + 1}. {question.title}</h3>
            <p className="subtle">{programming ? "编程题" : question.task_type === "SINGLE_CHOICE" ? "单选题" : "多选题"}</p>
            <ReviewQuestionContent question={question} selectedOptions={answer?.selected_option_ids} />
            {programming ? <>
              {question.review_code_available && <ReviewCode taskId={taskId} questionId={question.id} />}
            </> : <>
              {history.isSuccess && !answer?.selected_option_ids.length && <p className="subtle">{answer ? "本题未作答" : "暂无正式提交"}</p>}
              {score?.score != null && <p>本题得分 {score.score} / {score.max_score}</p>}
            </>}
            <AnswerExplanation taskId={taskId} questionId={question.id}
                  unavailable={question.ai_explanation_available ? undefined : "答案公开后可查看 AI 解析。"} />
          </article>;
        })}
      </div>
    </section>)}
    {data.workspace_flow && data.report_required
      ? <AttachmentReport taskId={taskId} readOnly requirements={data.report_requirements} />
      : report?.report && <article className="panel"><h3>已提交实验报告</h3>
        <p className="assessment-guidance-text">{report.report}</p>
      </article>}
  </section>;
}
