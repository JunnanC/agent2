import type { Assessment } from "@edu/api-client";
import { formatChoiceOptionLetters } from "@edu/ui";
import "@/pages/assessment.css";

export function ReviewQuestionContent({ question, selectedOptions, expandSamples }: {
  question: Assessment["questions"][number]; selectedOptions?: string[]; expandSamples?: boolean;
}) {
  return <>
    {question.description && <p className="assessment-guidance-text">{question.description}</p>}
    {question.instructions && question.instructions !== question.description
      && <p className="assessment-guidance-text">{question.instructions}</p>}
    {question.task_type === "PROGRAMMING" ? question.samples.length > 0 && <details open={expandSamples}>
      <summary>公开示例</summary>
      {question.samples.map((sample, i) => <div key={i} className="assessment-review-sample">
        <div><strong>输入 {i + 1}</strong><pre>{sample.input}</pre></div>
        <div><strong>输出 {i + 1}</strong><pre>{sample.output}</pre></div>
      </div>)}
    </details> : <ol type="A">{question.options.map((option) => <li key={option.id}>
      {option.text}{selectedOptions?.includes(option.id) && <strong> · 你的选择</strong>}
      {question.correct_option_ids?.includes(option.id) && <strong> · 正确答案</strong>}
    </li>)}</ol>}
    {question.task_type !== "PROGRAMMING" && Boolean(selectedOptions?.length)
      && <p>学生作答：{formatChoiceOptionLetters(question.options, selectedOptions!)}</p>}
  </>;
}
