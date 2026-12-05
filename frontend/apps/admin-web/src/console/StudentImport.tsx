import { useRef, useState, type FormEvent } from "react";
import { platformApi, type StudentImportRow } from "@edu/api-client";
import { ApiError, newIdempotencyKey } from "@edu/auth-client";

const ERROR_TEXT: Record<string, string> = {
  duplicate_identifier: "学号或用户名已存在，未修改原账号",
  ACCOUNT_ALREADY_EXISTS: "邮箱或用户名已存在",
  STUDENT_NUMBER_INVALID: "学号须为 3–32 位字母、数字、点、下划线或短横线",
  invalid_display_name: "学生姓名不能为空，且不能超过 64 字",
  PASSWORD_INVALID: "初始密码不符合强度要求",
};

function errorMessage(reason: unknown): string {
  if (reason instanceof ApiError) {
    const detail = reason.payload?.detail as Record<string, unknown> | undefined;
    for (const field of ["file", "csv", "initial_password", "password", "non_field_errors"]) {
      const value = detail?.[field];
      if (typeof value === "string") return value;
      if (Array.isArray(value) && typeof value[0] === "string") return value[0];
    }
    const code = reason.payload?.code;
    if (code && ERROR_TEXT[code]) return ERROR_TEXT[code];
  }
  return reason instanceof Error ? reason.message : "导入失败，请重试";
}

export function StudentImport({ onComplete }: { onComplete: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [password, setPassword] = useState("");
  const [rows, setRows] = useState<StudentImportRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const passwordValid = password.length >= 12 && /[a-zA-Z]/.test(password) && /[^a-zA-Z]/.test(password);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy || !file || !passwordValid) return;
    setBusy(true);
    setError("");
    key.current ??= newIdempotencyKey();
    try {
      const result = await platformApi.importStudentFile(file, password, key.current);
      setRows(result.rows);
      setFile(null);
      setPassword("");
      key.current = null;
      onComplete();
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  const created = rows.filter((row) => row.status === "CREATED").length;
  const failed = rows.filter((row) => row.status === "FAILED").length;

  function downloadTemplate() {
    const url = URL.createObjectURL(new Blob(["\ufeff学生学号,学生姓名\r\n"], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "学生账号导入模板.csv";
    link.click();
    URL.revokeObjectURL(url);
  }

  return <details className="panel student-import">
    <summary><strong>按文件批量创建学生账号</strong></summary>
    <form className="student-import-body" onSubmit={(event) => void submit(event)}>
      <p className="student-import-hint" id="student-import-help">文件包含“学生学号、学生姓名”两列，支持 Excel（.xlsx）和 CSV，每次 1–500 名，不超过 1 MiB。学号列请设为文本，以保留前导零。</p>
      <div className="student-import-actions">
        <input
          ref={fileInput}
          className="student-import-file"
          type="file"
          accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          aria-label="学生名单文件"
          aria-describedby="student-import-help"
          disabled={busy}
          tabIndex={-1}
          onChange={(event) => {
            const selected = event.target.files?.[0];
            event.target.value = "";
            if (!selected) return;
            setFile(null);
            setRows([]);
            key.current = null;
            if (!/\.(csv|xlsx)$/i.test(selected.name)) {
              setError("请选择 .xlsx 或 .csv 文件");
            } else if (selected.size > 1024 * 1024) {
              setError("文件不能超过 1 MiB");
            } else if (selected.size === 0) {
              setError("文件内容为空，请填写学生名单");
            } else {
              setFile(selected);
              setError("");
            }
          }}
        />
        <button type="button" className="btn student-import-picker" disabled={busy} onClick={() => fileInput.current?.click()}>选择名单文件</button>
        <span className="student-import-filename" role="status" title={file?.name}>{file?.name || "未选择文件"}</span>
        <button type="button" className="link student-import-template" onClick={downloadTemplate}>下载导入模板</button>
      </div>
      <div className="student-import-password">
        <label htmlFor="student-import-password">统一初始密码</label>
        <input id="student-import-password" className="field" type="password" autoComplete="new-password"
          value={password} minLength={12} maxLength={256} required disabled={busy}
          aria-describedby="student-import-password-help"
          onChange={(event) => { setPassword(event.target.value); key.current = null; setError(""); }} />
        <button type="submit" className="btn primary student-import-submit" disabled={busy || !file || !passwordValid}>
          {busy ? "正在创建…" : "创建学生账号"}
        </button>
      </div>
      <p className="student-import-hint" id="student-import-password-help">密码至少 12 位，包含字母和非字母字符。学生使用学号和此密码登录；重复学号不会覆盖原账号。</p>
      {error && <p className="student-import-error" role="alert">{error}</p>}
      {rows.length > 0 && <div className="student-import-result">
        <p role="status">已创建 <strong>{created}</strong> 个账号，失败 <strong>{failed}</strong> 行。</p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>文件行</th><th>学号</th><th>姓名</th><th>结果</th></tr></thead>
            <tbody>{rows.map((row) => <tr key={row.row_number}>
              <td data-label="文件行">{row.row_number}</td>
              <td data-label="学号" className="mono">{row.student_number}</td>
              <td data-label="姓名">{row.display_name || "—"}</td>
              <td data-label="结果">{row.status === "CREATED" ? "已创建" : ERROR_TEXT[row.error ?? ""] || "该行信息无效，请核对学号和姓名"}</td>
            </tr>)}</tbody>
          </table>
        </div>
      </div>}
    </form>
  </details>;
}
