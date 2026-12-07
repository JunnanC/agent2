import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { teachingApi, type ExtensionRequest } from "@edu/api-client";
import { Panel, RequestStateView, StatusBadge, useToast } from "@edu/ui";
import { allPages } from "@/lib/all-pages";
import { apiErrorMessage, formatDateTime } from "@/lib/format";
import "./extension-requests.css";

const labels = { PENDING: "待审核", APPROVED: "已批准", REJECTED: "已拒绝", CANCELLED: "已取消" };

export function ExtensionRequests({ courseId }: { courseId: string }) {
  const [status, setStatus] = useState("PENDING");
  const [target, setTarget] = useState<ExtensionRequest | null>(null);
  const [reason, setReason] = useState("");
  const toast = useToast();
  const client = useQueryClient();
  const queryKey = ["teaching-extension-requests", courseId];
  const requests = useQuery({
    queryKey: [...queryKey, status],
    queryFn: () => allPages(page => teachingApi.extensionRequests(courseId, {
      status: status === "ALL" ? undefined : status, page,
    })),
  });
  const review = useMutation({
    mutationFn: (decision: "APPROVE" | "REJECT") => {
      if (!target) throw new Error("请选择延期申请");
      return teachingApi.decideExtension(courseId, target.public_id, { decision, reason: reason.trim() }, target.row_version);
    },
    onSuccess: (_result, decision) => {
      setTarget(null); setReason("");
      void client.invalidateQueries({ queryKey });
      toast.notify(decision === "APPROVE" ? "延期申请已批准，学生截止时间已更新" : "延期申请已拒绝");
    },
    onError: error => {
      toast.notify(apiErrorMessage(error), "error");
      void client.invalidateQueries({ queryKey });
    },
  });
  const stale = Boolean(target && requests.data?.find(row => row.public_id === target.public_id)?.row_version !== target.row_version);
  return <Panel className="extension-requests-panel" title={<h2>实验延期申请</h2>}>
    <div className="extension-request-filters" role="group" aria-label="筛选延期申请">
      <button type="button" className="btn sm" aria-pressed={status === "PENDING"} disabled={review.isPending}
        onClick={() => { setStatus("PENDING"); setTarget(null); }}>待审核</button>
      <button type="button" className="btn sm" aria-pressed={status === "ALL"} disabled={review.isPending}
        onClick={() => { setStatus("ALL"); setTarget(null); }}>全部状态</button>
    </div>
    <RequestStateView loading={requests.isPending} error={requests.error} onRetry={() => void requests.refetch()}
      empty={!requests.data?.length} emptyState={<p className="empty">{status === "PENDING" ? "当前没有待审核的延期申请。" : "本课程暂无延期申请。"}</p>}>
      <ul className="work-list">
        {requests.data?.map(row => <li className="work-row extension-request-row" key={row.public_id}>
          <div className="extension-request-summary">
            <strong>{row.student_name}{row.student_number ? ` · ${row.student_number}` : ""}</strong>
            <span className="small">{row.publication_title} · 申请于 {formatDateTime(row.created_at)}</span>
            <span className="small">原截止：{formatDateTime(row.original_deadline)} → 申请截止：{formatDateTime(row.requested_deadline)}</span>
            <span className="small">申请理由：{row.reason}</span>
            {row.decisions.map(item => <span className="small" key={item.public_id}>
              {item.decision === "APPROVE" ? "批准" : "拒绝"}于 {formatDateTime(item.created_at)}{item.reason ? ` · ${item.reason}` : ""}
            </span>)}
          </div>
          <div className="extension-request-status"><StatusBadge tone={row.status === "PENDING" ? "warn" : row.status === "APPROVED" ? "good" : "neutral"}>{labels[row.status]}</StatusBadge></div>
          <div className="extension-request-action">{row.status === "PENDING" && <button type="button" className="btn sm" disabled={review.isPending}
            onClick={() => { setTarget(row); setReason(""); }}>审核延期</button>}</div>
        </li>)}
      </ul>
    </RequestStateView>
    {target && <form className="fields extension-review-form" aria-label="审核延期申请" onSubmit={event => { event.preventDefault(); review.mutate("APPROVE"); }}>
      <h3>审核 {target.student_name} 的延期申请</h3>
      <p>{target.publication_title}：批准后截止时间为 {formatDateTime(target.requested_deadline)}。</p>
      <p>申请理由：{target.reason}</p>
      <label>审批备注（选填）<textarea className="field" rows={2} maxLength={2000} value={reason}
        disabled={review.isPending} onChange={event => setReason(event.target.value)} /></label>
      {stale &&
        <p role="alert">申请状态已更新，请取消后重新选择申请。</p>}
      <div className="table-actions">
        <button type="button" className="btn" disabled={review.isPending} onClick={() => setTarget(null)}>取消</button>
        <button type="button" className="btn" disabled={review.isPending || stale}
          onClick={() => review.mutate("REJECT")}>拒绝延期</button>
        <button type="submit" className="btn primary" disabled={review.isPending || stale}>{review.isPending ? "处理中…" : "批准延期"}</button>
      </div>
    </form>}
  </Panel>;
}
