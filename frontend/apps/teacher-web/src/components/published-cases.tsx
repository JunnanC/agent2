import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { labAssessmentApi } from "@edu/api-client";
import { Modal } from "@edu/ui";

export function PublishedCases({ courseId, publicationId }: { courseId: string; publicationId: string }) {
  const [open, setOpen] = useState(false);
  const design = useQuery({
    queryKey: ["published-cases", courseId, publicationId],
    queryFn: () => labAssessmentApi.design(courseId, publicationId), enabled: open,
  });
  const questions = design.data?.design.questions.filter(q => q.task_type === "PROGRAMMING") ?? [];
  return <>
    <button type="button" className="btn sm" onClick={() => setOpen(true)}>查看测试用例</button>
    <Modal open={open} onClose={() => setOpen(false)} title="实验测试用例" wide
      actions={<button type="button" className="btn" onClick={() => setOpen(false)}>关闭</button>}>
      <p>这里显示发布时固定的用例。序号与学生最终运行结果一致。</p>
      {design.isPending && <p role="status">正在载入测试用例…</p>}
      {design.isError && <p role="alert">用例载入失败。<button className="btn" onClick={() => void design.refetch()}>重试</button></p>}
      {design.isSuccess && !questions.length && <p>本实验没有编程题。</p>}
      {questions.map((question, index) => <section className="section" key={index}>
        <h3>{index + 1}. {question.title}</h3>
        {[...(question.question_spec.samples ?? []).map(value => ({ ...value, hidden: false })),
          ...(question.marking_spec.hidden_cases ?? []).map(value => ({ ...value, hidden: true }))].map((value, number) =>
          <details key={number} className="assessment-published-case">
            <summary>用例 {number + 1} · {value.hidden ? "隐藏用例" : "公开示例"}</summary>
            <div className="assessment-sample">
              <div><strong>输入</strong><pre>{value.input || "（空输入）"}</pre></div>
              <div><strong>预期输出</strong><pre>{value.output || "（空输出）"}</pre></div>
            </div>
          </details>)}
      </section>)}
    </Modal>
  </>;
}
