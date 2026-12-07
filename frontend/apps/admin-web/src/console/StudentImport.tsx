import { useRef, useState, type FormEvent } from "react";
import {
  platformApi, type StudentImportRow, type StudentImportPreview,
  type StudentImportMapping, type StudentActivationExcel,
} from "@edu/api-client";
import { ApiError, newIdempotencyKey } from "@edu/auth-client";

const ERROR_TEXT: Record<string, string> = {
  duplicate_identifier: "学号或用户名已存在，未修改原账号",
  ACCOUNT_ALREADY_EXISTS: "邮箱或用户名已存在",
  STUDENT_NUMBER_INVALID: "学号须为 3–32 位字母、数字、点、下划线或短横线",
  invalid_display_name: "学生姓名不能为空，且不能超过 64 字",
  invalid_class_name: "专业班级不能超过 128 字",
};

function errorMessage(reason: unknown): string {
  if (reason instanceof ApiError) {
    const detail = reason.payload?.detail as Record<string, unknown> | undefined;
    for (const field of ["file", "csv", "sheet_index", "header_row", "column_mapping", "non_field_errors"]) {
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
  const [preview, setPreview] = useState<StudentImportPreview | null>(null);
  const [mapping, setMapping] = useState<StudentImportMapping>({});
  const [excel, setExcel] = useState<StudentActivationExcel | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewOptions, setPreviewOptions] = useState({ sheetIndex: 0, headerRow: undefined as number | undefined });
  const [rows, setRows] = useState<StudentImportRow[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const key = useRef<string | null>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const mappingValues = Object.values(mapping);
  const mappingValid = mapping.student_number !== undefined && mapping.display_name !== undefined
    && new Set(mappingValues).size === mappingValues.length;
  const ready = file && preview && preview.row_count > 0 && preview.row_count <= 500 && mappingValid;
  const disabled = busy || previewBusy;

  function downloadExcel(value: StudentActivationExcel) {
    const bytes = Uint8Array.from(atob(value.content_base64), (character) => character.charCodeAt(0));
    downloadBlob(new Blob([bytes], { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" }), value.filename);
  }

  async function loadPreview(selected: File, sheetIndex = 0, headerRow?: number) {
    setPreviewBusy(true);
    setPreview(null);
    setMapping({});
    setError("");
    setPreviewOptions({ sheetIndex, headerRow });
    key.current = null;
    try {
      const result = await platformApi.previewStudentFile(selected, sheetIndex, headerRow);
      setPreview(result);
      const { student_number, display_name, class_name } = result.suggested_mapping;
      setMapping(Object.fromEntries(Object.entries({ student_number, display_name, class_name })
        .filter(([, value]) => value !== undefined)));
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setPreviewBusy(false);
    }
  }

  function changeMapping(field: keyof StudentImportMapping, value: string) {
    setMapping((previous) => {
      const next = { ...previous };
      if (value === "") delete next[field];
      else next[field] = Number(value);
      return next;
    });
    key.current = null;
    setError("");
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (disabled || !ready) return;
    setBusy(true);
    setError("");
    key.current ??= newIdempotencyKey();
    try {
      const result = await platformApi.importStudentFile(file, {
        sheet_index: preview.sheet_index, header_row: preview.header_row, column_mapping: mapping,
      }, key.current);
      setRows(result.rows);
      setExcel(result.activation_excel ?? null);
      setFile(null);
      setPreview(null);
      setMapping({});
      key.current = null;
      onComplete();
      if (result.activation_excel) {
        try { downloadExcel(result.activation_excel); }
        catch { setError("账号已创建，自动下载失败，请点击“重新下载激活码 Excel”。"); }
      }
    } catch (reason) {
      setError(errorMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  const created = rows.filter((row) => row.status === "CREATED").length;
  const failed = rows.filter((row) => row.status === "FAILED").length;

  function downloadBlob(blob: Blob, filename: string) {
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = filename;
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function downloadTemplate() {
    downloadBlob(new Blob(["\ufeff学号,姓名,班级\r\n"], { type: "text/csv;charset=utf-8" }), "学生账号导入模板.csv");
  }

  return <details className="panel student-import">
    <summary><strong>按文件批量创建学生账号</strong></summary>
    <form className="student-import-body" onSubmit={(event) => void submit(event)}>
      <p className="student-import-hint" id="student-import-help">支持 Excel（.xlsx）和 CSV，每次 1–500 名，不超过 1 MiB。上传后选择表头行，将文件列映射到学生字段；标题、空行和额外列可以保留。</p>
      <div className="student-import-actions">
        <input
          ref={fileInput}
          className="student-import-file"
          type="file"
          accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          aria-label="学生名单文件"
          aria-describedby="student-import-help"
          disabled={disabled}
          tabIndex={-1}
          onChange={(event) => {
            const selected = event.target.files?.[0];
            event.target.value = "";
            if (!selected) return;
            setFile(null);
            setRows([]);
            setExcel(null);
            setPreview(null);
            setMapping({});
            key.current = null;
            if (!/\.(csv|xlsx)$/i.test(selected.name)) {
              setError("请选择 .xlsx 或 .csv 文件");
            } else if (selected.size > 1024 * 1024) {
              setError("文件不能超过 1 MiB");
            } else if (selected.size === 0) {
              setError("文件内容为空，请填写学生名单");
            } else {
              setFile(selected);
              void loadPreview(selected);
            }
          }}
        />
        <button type="button" className="btn student-import-picker" disabled={disabled} onClick={() => fileInput.current?.click()}>选择名单文件</button>
        <span className="student-import-filename" role="status" title={file?.name}>{previewBusy ? "正在读取文件…" : file?.name || "未选择文件"}</span>
        <button type="button" className="link student-import-template" onClick={downloadTemplate}>下载导入模板</button>
      </div>
      {file && !preview && !previewBusy && <button type="button" className="btn" onClick={() => void loadPreview(file, previewOptions.sheetIndex, previewOptions.headerRow)}>重新读取文件</button>}
      {preview && <>
        <div className="student-import-settings">
          <label>工作表
            <select className="field" aria-label="工作表" value={preview.sheet_index} disabled={disabled}
              onChange={(event) => file && void loadPreview(file, Number(event.target.value))}>
              {preview.sheets.map((sheet) => <option key={sheet.index} value={sheet.index}>{sheet.name}</option>)}
            </select>
          </label>
          <label>表头行
            <select className="field" aria-label="表头行" value={preview.header_row} disabled={disabled || preview.total_rows === 0}
              onChange={(event) => file && void loadPreview(file, preview.sheet_index, Number(event.target.value))}>
              {Array.from({ length: Math.max(preview.total_rows, 1) }, (_, index) => <option key={index} value={index + 1}>第 {index + 1} 行</option>)}
            </select>
          </label>
        </div>
        {preview.columns.length > 0 && <fieldset className="student-import-mapping" disabled={disabled}>
          <legend>字段映射</legend>
          <p className="student-import-hint">选择每个学生字段对应的文件列，括号中的数字是列号。</p>
          <div className="student-import-settings">
            {([["student_number", "学生学号", true], ["display_name", "学生姓名", true], ["class_name", "专业班级", false]] as const).map(([field, label, required]) =>
              <label key={field}>{label}{required ? "（必填）" : "（可选）"}
                <select className="field" aria-label={`${label}映射`} required={required} value={mapping[field] ?? ""}
                  onChange={(event) => changeMapping(field, event.target.value)}>
                  <option value="">{required ? "请选择文件列" : "不导入此字段"}</option>
                  {preview.columns.map((column) => <option key={column.index} value={column.index}>{column.label}（第 {column.index + 1} 列）</option>)}
                </select>
              </label>)}
          </div>
          {new Set(mappingValues).size !== mappingValues.length && <p className="student-import-error" role="alert">不同学生字段不能映射到同一列。</p>}
        </fieldset>}
        {preview.row_count > 0 ? <div className="student-import-preview">
          <p className="student-import-hint">共 {preview.row_count} 行，以下预览前 {preview.preview_rows.length} 行。专业班级用于记录和导出。</p>
          <div className="table-wrap"><table>
            <thead><tr><th>文件行</th><th>学生学号</th><th>学生姓名</th><th>专业班级</th></tr></thead>
            <tbody>{preview.preview_rows.map((row) => <tr key={row.row_number}>
              <td data-label="文件行">{row.row_number}</td>
              {([["student_number", "学生学号"], ["display_name", "学生姓名"], ["class_name", "专业班级"]] as const).map(([field, label]) =>
                <td key={field} data-label={label}>{mapping[field] === undefined ? "未映射" : row.values[mapping[field]!] || "—"}</td>)}
            </tr>)}</tbody>
          </table></div>
        </div> : <p role="status">当前工作表的表头之后没有学生数据，请切换工作表或表头行。</p>}
        {preview.row_count > 500 && <p className="student-import-error" role="alert">每次最多导入 500 名学生，请拆分文件。</p>}
      </>}
      <div className="student-import-actions">
        <button type="submit" className="btn primary student-import-submit" disabled={disabled || !ready}>
          {busy ? "正在创建…" : "创建账号并下载激活码"}
        </button>
        {excel && <button type="button" className="btn" onClick={() => {
          try { downloadExcel(excel); setError(""); }
          catch { setError("下载失败，请重试下载激活码 Excel。"); }
        }}>重新下载激活码 Excel</button>}
      </div>
      <p className="student-import-hint">创建成功后自动下载激活码 Excel，激活码 7 天有效。学生在登录页选择“激活导入账号”，填写学号、激活码并设置密码。重复学号不会覆盖原账号。</p>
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
              <td data-label="结果">{row.status === "CREATED" ? row.activation_code ? "待激活，激活码已生成" : "已创建" : ERROR_TEXT[row.error ?? ""] || "该行信息无效，请核对学号和姓名"}</td>
            </tr>)}</tbody>
          </table>
        </div>
      </div>}
    </form>
  </details>;
}
