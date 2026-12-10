import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { assessmentApi, type Task } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Icon, Modal, RequestStateView, StatusBadge } from "@edu/ui";
import { formatDateTime, studentTaskAccess, studentTaskStatus, taskStatusTone } from "@/lib/task-format";
import { groupAssessmentQuestions } from "@/lib/assessment-questions";
import { AnswerExplanation } from "./answer-explanation";
import { ReviewQuestionContent } from "./review-question-content";
import "./experiment-review-dialog.css";

export function ExperimentReviewDialog({ tasks, loading, error, onRetry, onClose }: {
  tasks: Task[]; loading: boolean; error: unknown; onRetry: () => void; onClose: () => void;
}) {
  const navigate = useNavigate();
  const [selected, setSelected] = useState<Task | null>(null);
  const content = useRef<HTMLDivElement>(null);
  const previous = useRef(selected);
  const taskId = selected?.public_id ?? "";
  const assessment = useQuery({
    queryKey: keys.assessment(taskId), queryFn: () => assessmentApi.get(taskId), enabled: Boolean(selected),
  });
  const paper = assessment.data;

  useEffect(() => {
    if (previous.current === selected) return;
    previous.current = selected;
    if (content.current?.parentElement) content.current.parentElement.scrollTop = 0;
    content.current?.focus({ preventScroll: true });
  }, [selected]);

  return <Modal open wide title={selected?.title ?? "全部实验"} eyebrow={selected ? "题目列表" : undefined} onClose={onClose}
    actions={<>
      {selected && <button className="btn" type="button" onClick={() => setSelected(null)}>
        <Icon name="arrow-left" size={16} />返回实验列表
      </button>}
      <button className="btn" type="button" onClick={onClose}>关闭</button>
    </>}>
    <div className="experiment-dialog-content" ref={content} tabIndex={-1}>
      {!selected ? <RequestStateView loading={loading} error={error} onRetry={onRetry}
        empty={!tasks.length} emptyState={<p>暂无实验任务。</p>}>
        <ul className="experiment-dialog-list">
          {tasks.map((task) => {
            const access = studentTaskAccess(task);
            const review = access.label === "查看答卷" && !access.href.endsWith("/assessment");
            return <li key={task.public_id}>
              <button className="experiment-dialog-row experiment-dialog-task" type="button"
                onClick={() => {
                  if (review) setSelected(task);
                  else { onClose(); navigate(access.href); }
                }}>
                <span><strong>{task.title}</strong>
                  <small>截止 {formatDateTime(task.effective_deadline || task.window_end)}</small>
                </span>
                <StatusBadge tone={taskStatusTone(task.status)}>{studentTaskStatus(task)}</StatusBadge>
                <span className="experiment-dialog-action">{access.label}<Icon name="chevron-right" size={15} /></span>
              </button>
            </li>;
          })}
        </ul>
      </RequestStateView> : <RequestStateView loading={assessment.isPending} error={assessment.error}
        onRetry={() => void assessment.refetch()} empty={!paper?.questions.length}
        emptyState={<p>本实验没有题目。</p>}>
        <div key={taskId}>
          {groupAssessmentQuestions(paper?.questions ?? []).map(group => <section className="assessment-review-group" aria-label={group.label} key={group.kind}>
            <h2>{group.label}（{group.questions.length} 题）</h2>
            <ol className="experiment-dialog-list" aria-label={`${group.label}列表`}>
              {group.questions.map((question, index) => <li key={question.id}>
                <AnswerExplanation taskId={taskId} questionId={question.id}
                  unavailable={question.ai_explanation_available ? undefined : "答案公开后可查看 AI 解析。"}
                  heading={<div className="experiment-question-heading">
                    <h3>{index + 1}. {question.title}</h3>
                    <small>{question.task_type === "PROGRAMMING" ? "编程题" : question.task_type === "SINGLE_CHOICE" ? "单选题" : "多选题"}</small>
                  </div>}>
                  <div className="experiment-question-content"><ReviewQuestionContent question={question} expandSamples /></div>
                </AnswerExplanation>
              </li>)}
            </ol>
          </section>)}
        </div>
      </RequestStateView>}
    </div>
  </Modal>;
}
