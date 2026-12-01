import { expect, it } from "vitest";
import type { Task } from "@edu/api-client";
import { studentTaskAccess, studentTaskHref } from "./task-format";

const now = Date.parse("2026-11-30T12:00:00Z");
const task: Task = { public_id: "task-1", course_id: "course-1", publication_id: "pub-1", title: "实验", status: "ASSIGNED", progress: 0,
  allowed_actions: [], blockers: [], row_version: "1", assessment_available: true,
  window_start: "2026-11-30T11:00:00Z", effective_deadline: "2026-11-30T13:00:00Z" };

it("开放且无阻塞的实验直接进入答题页", () => {
  expect(studentTaskHref(task, now)).toBe("/experiments/task-1/assessment");
});

it.each<Partial<Task>>([
  { assessment_available: false }, { blockers: [{ code: "PREREQUISITE_REQUIRED" }] },
  { window_start: "2026-11-30T12:00:01Z" }, { effective_deadline: "2026-11-30T12:00:00Z" },
  { status: "WITHDRAWN" }, { status: "FAILED" },
])("不可答题的实验保留详情入口：%j", patch => {
  expect(studentTaskHref({ ...task, ...patch }, now)).toBe("/experiments/task-1");
});

it("截止后使用同一个实验地址查看答卷，撤回的实验只提供详情", () => {
  const completed = { ...task, status: "COMPLETED" as const, effective_deadline: "2026-11-30T12:00:00Z" };
  expect(studentTaskAccess(completed, now)).toEqual({ href: "/experiments/task-1", label: "查看答卷", taking: false });
  expect(studentTaskAccess({ ...completed, status: "WITHDRAWN" as Task["status"] }, now).label).toBe("查看详情");
});
