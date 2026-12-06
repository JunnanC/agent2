import type { Assessment } from "@edu/api-client";

/** Match the answering workbench: choices first, then programs, preserving each part's order. */
export function groupAssessmentQuestions(questions: Assessment["questions"]) {
  return [
    { kind: "CHOICE", label: "选择题", questions: questions.filter(question => question.task_type !== "PROGRAMMING") },
    { kind: "PROGRAMMING", label: "编程题", questions: questions.filter(question => question.task_type === "PROGRAMMING") },
  ].filter(group => group.questions.length > 0);
}
