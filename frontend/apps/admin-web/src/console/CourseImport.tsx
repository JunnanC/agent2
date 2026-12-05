import { useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { newIdempotencyKey, request } from "@edu/auth-client";
import type { ImportJob } from "@edu/api-client";
import { copyText } from "@edu/ui";
import { ErrorState, Table } from "./ui";

const statusText: Record<string, string> = {
  PRECHECKING: "正在预检", PENDING: "等待预检", READY: "预检完成", RUNNING: "正在导入",
  COMPLETED: "导入完成", FAILED: "导入失败", PRECHECK_FAILED: "预检失败",
};
const errorText: Record<string, string> = {
  IDENTITY_REQUIRED: "请填写学号", INVALID_STUDENT_NUMBER: "学号格式无效",
  DUPLICATE_STUDENT_NUMBER: "文件内学号重复", STUDENT_NAME_REQUIRED: "请填写姓名",
  IDENTITY_MISMATCH: "学号与姓名不匹配", STUDENT_UNAVAILABLE: "该学生账号不可用",
  USER_NOT_FOUND: "找不到可用学生账号", ENROLLMENT_FAILED: "入班失败，请检查课程状态与人数上限",
};

function download(name: string, csv: string) {
  const url = URL.createObjectURL(new Blob([`\ufeff${csv}`], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url; link.download = name; link.click(); URL.revokeObjectURL(url);
}

export function CourseImport({ courseId, onComplete }: { courseId: string; onComplete: () => void }) {
  const [params, setParams] = useSearchParams();
  const jobId = params.get("job") ?? "";
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [submitted, setSubmitted] = useState("");
  const [error, setError] = useState("");
  const [copiedRow, setCopiedRow] = useState<number | null>(null);
  const completed = useRef("");
  const client = useQueryClient();
  const path = `/platform/courses/${courseId}/enrollment-imports`;
  const history = useQuery({ queryKey: ["admin-console", path],
    queryFn: () => request<Array<{ public_id: string; filename: string; status: string }>>(path).then((r) => r.data) });
  const job = useQuery({ queryKey: ["admin-console", path, jobId], enabled: Boolean(jobId),
    queryFn: () => request<ImportJob>(`${path}/${jobId}`).then((r) => r.data),
    refetchInterval: (query) => ["COMPLETED", "FAILED", "PRECHECK_FAILED"].includes(query.state.data?.status ?? "") ? false : 1500 });
  const data = job.data;
  useEffect(() => {
    if (data?.status === "COMPLETED" && completed.current !== jobId) {
      completed.current = jobId;
      onComplete();
      void client.invalidateQueries({ queryKey: ["admin-console", path] });
    }
  }, [data?.status, jobId, onComplete, client, path]);
  const selectJob = (id: string) => {
    setError("");
    setCopiedRow(null);
    setParams((current) => { const next = new URLSearchParams(current); if (id) next.set("job", id); else next.delete("job"); return next; });
  };
  const pending = busy || Boolean(jobId && (job.isPending ||
    ["PENDING", "PRECHECKING", "RUNNING"].includes(data?.status ?? "") ||
    (data?.status === "READY" && submitted === jobId)));

  async function precheck() {
    if (!file || pending) return;
    setBusy(true); setError("");
    try {
      const body = new FormData(); body.append("file", file);
      const result = await request<ImportJob>(`${path}/precheck`, { method: "POST", body, idempotencyKey: newIdempotencyKey() });
      selectJob(result.data.public_id ?? result.data.job_id);
      setFile(null);
      void history.refetch();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "预检提交失败，请重试"); }
    finally { setBusy(false); }
  }
  async function execute() {
    if (pending || data?.status !== "READY") return;
    setBusy(true); setError("");
    try {
      await request(`${path}/${jobId}`, { method: "POST", body: {}, idempotencyKey: newIdempotencyKey() });
      setSubmitted(jobId);
      void job.refetch();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "导入提交失败，请重试"); }
    finally { setBusy(false); }
  }
  async function renew(rowNo: number) {
    setBusy(true); setError("");
    try {
      await request(`${path}/${jobId}`, { method: "PATCH", body: { row_no: rowNo } });
      void job.refetch();
    } catch (reason) { setError(reason instanceof Error ? reason.message : "激活码更新失败"); }
    finally { setBusy(false); }
  }

  async function copyActivation(rowNo: number, code: string) {
    setError("");
    setCopiedRow(null);
    if (await copyText(code)) setCopiedRow(rowNo);
    else setError("浏览器未允许复制，请选中激活码手动复制");
  }

  return <details className="panel course-import" open={Boolean(jobId)}>
    <summary><strong>批量导入课程学生</strong></summary>
    <div className="course-import-body">
      <p className="muted">上传 CSV 或 Excel 名单，填写学号和姓名。已有账号直接入班，新学生生成待激活账号。</p>
      <div className="course-import-actions">
        <label>学生名单<input type="file" accept=".csv,.xlsx" aria-label="课程学生名单文件" disabled={pending}
          onChange={(e) => {
            const selected = e.target.files?.[0];
            setError("");
            if (selected && selected.size > 10 * 1024 * 1024) { setFile(null); setError("名单文件不能超过 10 MiB"); }
            else setFile(selected ?? null);
            e.target.value = "";
          }} /></label>
        <span className="muted">{file?.name || "未选择文件"}</span>
        <button className="link" onClick={() => download("课程学生名单模板.csv", "student_number,display_name\r\n")}>下载名单模板</button>
        <button className="primary" disabled={!file || pending} onClick={() => void precheck()}>预检名单</button>
      </div>
      {history.error ? <ErrorState error={history.error} retry={() => void history.refetch()} /> : Boolean(history.data?.length) && <label className="import-history">导入记录 <select aria-label="导入记录" value={jobId} disabled={pending} onChange={(e) => selectJob(e.target.value)}>
        <option value="">请选择导入记录</option>{history.data?.map((entry) => <option key={entry.public_id} value={entry.public_id}>{entry.filename} · {statusText[entry.status] || entry.status}</option>)}
      </select></label>}
      {error && <p role="alert" className="form-error">{error}</p>}
      {copiedRow != null && <p role="status">第 {copiedRow} 行激活码已复制</p>}
      {jobId && (job.error ? <ErrorState error={job.error} retry={() => void job.refetch()} /> : <div className="course-import-result">
        <p role="status">{job.isPending ? "正在加载导入任务" : statusText[data?.status ?? ""] || "正在处理"}</p>
        {data?.status === "READY" && <>
          <p>共 {data.summary?.total ?? 0} 行，可导入 {data.summary?.valid ?? 0} 行，错误 {data.summary?.errors ?? 0} 行。错误行将跳过。</p>
          <button className="primary" disabled={pending || !data.summary?.valid} onClick={() => void execute()}>{submitted === jobId ? "正在导入…" : "确认导入课程"}</button>
        </>}
        {data?.status === "COMPLETED" && <p>已入班 {data.summary?.succeeded ?? 0} 人，新建 {data.summary?.created ?? 0} 个待激活账号，失败 {data.summary?.failed ?? 0} 行。</p>}
        {data?.items?.some((row) => row.activation_code) && <button onClick={() => {
          const escape = (value: string) => `"${value.replace(/"/g, '""')}"`;
          download("课程学生激活码.csv", "学号,姓名,激活码\r\n" + data.items!.filter((row) => row.activation_code)
            .map((row) => [row.student_number || "", row.student_name || "", row.activation_code!].map(escape).join(",")).join("\r\n"));
        }}>下载学生激活码</button>}
        {Boolean(data?.items?.length) && <Table headings={["文件行", "学号", "姓名", "结果", "激活码"]}>
          {data?.items?.map((row) => <tr key={row.row_no}>
            <td data-label="文件行" className="num">{row.row_no}</td><td data-label="学号" className="mono">{row.student_number || "—"}</td><td data-label="姓名">{row.student_name || "—"}</td>
            <td data-label="结果">{row.error_code ? errorText[row.error_code] || row.error_code : row.status === "SUCCEEDED" ? "已入班" : "可导入"}</td>
            <td data-label="激活码" className="activation-code"><div className="activation-code-value">
              <span>{row.activation_code || "—"}</span>
              {(row.activation_code || row.activation_can_renew) && <div className="activation-code-actions">
                {row.activation_code && <button type="button" className="link" aria-label={`复制 ${row.student_name || row.student_number || `第 ${row.row_no} 行`} 的激活码`}
                  onClick={() => void copyActivation(row.row_no, row.activation_code!)}>复制激活码</button>}
                {row.activation_can_renew && <button className="link" disabled={busy} onClick={() => void renew(row.row_no)}>重新生成激活码</button>}
              </div>}
            </div></td>
          </tr>)}
        </Table>}
      </div>)}
    </div>
  </details>;
}
