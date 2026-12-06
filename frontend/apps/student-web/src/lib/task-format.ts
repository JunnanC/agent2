import type { Task } from "@edu/api-client";

export function formatDateTime(value?: string | null): string {
  if (!value) return "未设置";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return `${date.getMonth() + 1} 月 ${date.getDate()} 日 ${String(date.getHours()).padStart(2, "0")}:${String(date.getMinutes()).padStart(2, "0")}`;
}

export function formatDate(value?: string | null, includeYear = false): string {
  if (!value) return "未设置";
  const date = new Date(value.length === 10 ? `${value}T12:00:00` : value);
  if (Number.isNaN(date.getTime())) return value;
  return `${includeYear ? `${date.getFullYear()} 年 ` : ""}${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

export function relativeTime(value?: string | null): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const diff = Date.now() - date.getTime();
  if (diff < 60_000) return "刚刚";
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`;
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`;
  return formatDate(value);
}

const TASK_STATUS_LABEL: Record<string, string> = {
  ASSIGNED: "待开始",
  IN_PROGRESS: "进行中",
  REPORT_DRAFT: "报告草稿",
  SUBMITTED: "已提交",
  UNDER_REVIEW: "评审中",
  APPROVED: "已通过",
  COMPLETED: "已完成",
  REJECTED: "需修改",
  EXPIRED: "已过期",
  CANCELLED: "已撤回",
  FAILED: "需处理",
  WITHDRAWN: "已撤回",
};

const TASK_STATUS_TONE: Record<string, "good" | "warn" | "blue" | "bad" | "neutral"> = {
  ASSIGNED: "warn",
  IN_PROGRESS: "good",
  REPORT_DRAFT: "good",
  SUBMITTED: "blue",
  UNDER_REVIEW: "blue",
  APPROVED: "good",
  COMPLETED: "good",
  REJECTED: "bad",
  EXPIRED: "neutral",
  CANCELLED: "neutral",
  FAILED: "bad",
  WITHDRAWN: "neutral",
};

export function taskStatusLabel(status: string): string {
  return TASK_STATUS_LABEL[status] ?? status.replace(/_/g, " ").toLowerCase();
}

export function taskStatusTone(status: string): "good" | "warn" | "blue" | "bad" | "neutral" {
  return TASK_STATUS_TONE[status] ?? "neutral";
}

/** 是否可以参加整体实验进程（用于日历与列表过滤） */
export function isTaskActionable(task: Pick<Task, "status" | "allowed_actions" | "blockers">): boolean {
  return !["COMPLETED", "WITHDRAWN"].includes(task.status);
}

const BLOCKED_ASSESSMENT_STATUSES = ["WITHDRAWN", "FAILED", "CANCELLED", "ARCHIVING"];
const COMPLETED_ASSESSMENT_STATUSES = ["COMPLETED", "APPROVED"];

export function studentTaskAccess(task: Task, now = Date.now()) {
  const deadline = task.effective_deadline || task.window_end;
  const closed = Boolean(deadline && now >= Date.parse(deadline)) || ["EXPIRED"].includes(task.status);
  const complete = COMPLETED_ASSESSMENT_STATUSES.includes(task.status);
  const detail = `/experiments/${task.public_id}`;
  if (!task.assessment_available || BLOCKED_ASSESSMENT_STATUSES.includes(task.status)
    || (task.window_start && now < Date.parse(task.window_start))) {
    return { href: detail, label: "查看详情", taking: false };
  }
  if (closed || task.submitted_at) return { href: detail, label: "查看答卷", taking: false };
  if (task.blockers?.length) return { href: detail, label: "查看详情", taking: false };
  return {
    href: `${detail}/assessment`, taking: !complete,
    label: complete ? "查看答卷" : ["IN_PROGRESS", "REPORT_DRAFT", "READY"].includes(task.status) ? "继续答题" : "进入实验答题",
  };
}

export function studentTaskHref(task: Task, now = Date.now()): string {
  return studentTaskAccess(task, now).href;
}

export function studentTaskStatus(task: Task): string {
  if (task.submitted_at) return "已提交";
  const deadline = task.effective_deadline || task.window_end;
  if (deadline && Date.parse(deadline) <= Date.now()
    && ["ASSIGNED", "PROVISIONING", "READY", "IN_PROGRESS", "REPORT_DRAFT", "EXPIRED"].includes(task.status)) {
    return "已截止";
  }
  return taskStatusLabel(task.status);
}

export const ACTION_LABELS: Record<string, string> = {
  start: "开始任务",
  enter: "进入工作台",
  retry: "重试任务",
  complete: "完成任务",
  extension: "申请延期",
  request_extension: "申请延期",
  submit_report: "提交报告",
  view_workbench: "查看工作台",
  cancel_provisioning: "取消准备",
  drop: "退出任务",
};

export function actionLabel(action: string): string {
  return ACTION_LABELS[action] ?? action;
}
