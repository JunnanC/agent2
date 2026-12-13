import { useState } from "react";
import { createPortal } from "react-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { taskApi } from "@edu/api-client";
import type { Task } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import { Button, ErrorState, Modal, useToast } from "@edu/ui";
import { formatDateTime } from "@/lib/task-format";

export function TaskExtension({ task }: { task: Task }) {
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [deadline, setDeadline] = useState("");
  const client = useQueryClient();
  const toast = useToast();
  const canExtend = !task.submitted_at
    && !["SUBMITTED", "UNDER_REVIEW", "APPROVED", "COMPLETED", "CANCELLED", "WITHDRAWN", "EXPIRED"].includes(task.status)
    && task.allowed_actions.some(action => ["extension", "request_extension"].includes(action.toLowerCase()));
  const extensions = useQuery({
    queryKey: keys.taskExtension(task.public_id),
    queryFn: () => taskApi.extensions(task.public_id),
    enabled: open,
  });
  const pending = extensions.data?.some(item => item.status === "PENDING");
  const validDeadline = Boolean(deadline && Number.isFinite(Date.parse(deadline))
    && Date.parse(deadline) > Math.max(Date.now(), Date.parse(task.effective_deadline || task.window_end || "") || 0));
  const extension = useMutation({
    mutationFn: () => taskApi.requestExtension(task.public_id, {
      reason: reason.trim(), requested_deadline: new Date(deadline).toISOString(),
    }, task.row_version),
    onSuccess: async () => {
      toast.notify("延期申请已提交，等待审核");
      setOpen(false);
      setReason("");
      setDeadline("");
      await Promise.all([
        extensions.refetch(),
        client.invalidateQueries({ queryKey: keys.tasks() }),
      ]);
    },
    onError: (error) => {
      toast.notify(error instanceof Error ? error.message : "延期申请失败，请稍后重试", "error");
      void client.invalidateQueries({ queryKey: keys.tasks() });
    },
  });
  if (!canExtend) return null;
  const close = () => { if (!extension.isPending) setOpen(false); };
  return <>
    <Button className="sm" onClick={() => setOpen(true)}>{pending ? "延期申请待审核" : "申请延期"}</Button>
    {createPortal(<Modal open={open} onClose={close} title="申请实验延期"
      actions={<><Button disabled={extension.isPending} onClick={close}>关闭</Button>
        {!pending && <Button variant="primary"
          disabled={!extensions.isSuccess || extensions.isFetching || !reason.trim() || !validDeadline || extension.isPending}
          onClick={() => extension.mutate()}>{extension.isPending ? "提交中…" : "提交延期申请"}</Button>}
      </>}>
      <p><strong>{task.title}</strong></p>
      <p>当前截止：{formatDateTime(task.effective_deadline || task.window_end)}</p>
      {extensions.isPending && <p role="status">正在读取延期申请…</p>}
      {extensions.isError && <ErrorState error={extensions.error} title="无法读取延期申请"
        onRetry={() => void extensions.refetch()} />}
      {Boolean(extensions.data?.length) && <section aria-label="延期申请记录">
        <h2>延期申请记录</h2>
        <ul className="plain-list">{extensions.data?.map(item => <li key={item.public_id}>
          <p {...(item.status === "PENDING" ? { role: "status" } : {})}>
            <strong>{({ PENDING: "延期申请待审核", APPROVED: "延期申请已批准", REJECTED: "延期申请已拒绝", CANCELLED: "延期申请已取消" })[item.status]}</strong>
            ：申请至 {formatDateTime(item.requested_deadline)}。
          </p>
          <p className="subtle">申请时间：{formatDateTime(item.created_at)} · 原截止：{formatDateTime(item.original_deadline)}</p>
          <p>申请原因：{item.reason || "未填写"}</p>
          {item.status === "APPROVED" && item.effective_deadline && <p>本次批准至：{formatDateTime(item.effective_deadline)}</p>}
          {item.decisions.map(decision => <p key={decision.public_id}>
            {decision.decision === "APPROVE" ? "批准" : "拒绝"}时间：{formatDateTime(decision.created_at)}
            <span> · 教师备注：{decision.reason || "未填写"}</span>
          </p>)}
        </li>)}</ul>
      </section>}
      {!pending && <>
        <label className="form-label" htmlFor={`extension-deadline-${task.public_id}`}>申请延期至</label>
        <input id={`extension-deadline-${task.public_id}`} className="field" type="datetime-local" value={deadline}
          disabled={extension.isPending} onChange={event => setDeadline(event.target.value)} />
        <p className="subtle">请选择晚于当前时间和实验截止时间的日期和时间。</p>
        <label className="form-label" htmlFor={`extension-reason-${task.public_id}`}>申请原因</label>
        <textarea id={`extension-reason-${task.public_id}`} className="field" rows={3} value={reason}
          disabled={extension.isPending} onChange={event => setReason(event.target.value)} />
      </>}
    </Modal>, document.body)}
  </>;
}
