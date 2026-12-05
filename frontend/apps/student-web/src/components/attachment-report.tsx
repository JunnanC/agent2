import { useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { assessmentApi, labAssessmentApi } from "@edu/api-client";
import { newIdempotencyKey } from "@edu/auth-client";
import { LoadingState, useToast } from "@edu/ui";
import { formatDateTime } from "@/lib/task-format";
import { AssetActions } from "./asset-actions";

export function AttachmentReport({ taskId, onChange, requirements, readOnly = false }: {
  taskId: string; onChange?: () => void; requirements?: string; readOnly?: boolean;
}) {
  const toast = useToast();
  const report = useQuery({
    queryKey: ["attachment-report", taskId], queryFn: () => assessmentApi.attachmentReport(taskId),
    refetchInterval: 10000,
  });
  const [file, setFile] = useState<File | null>(null);
  const uploadKey = useRef<string | undefined>(undefined);
  const [uploading, setUploading] = useState(false);
  const form = useRef<HTMLFormElement>(null);
  const data = report.data;
  if (report.isPending) return <LoadingState label="正在载入实验报告" />;
  if (!data) return <p role="alert">无法读取实验报告。 <button className="btn" onClick={() => void report.refetch()}>重试</button></p>;
  async function upload() {
    if (!file) return;
    setUploading(true);
    try {
      uploadKey.current ??= newIdempotencyKey();
      await assessmentApi.submitReport(taskId, file, uploadKey.current);
      form.current?.reset();
      setFile(null);
      await report.refetch();
      onChange?.();
      toast.notify(data?.direct_assessment ? "报告已保存，整体提交后教师可见" : "实验报告已提交");
    } catch (error) {
      toast.notify(error instanceof Error ? error.message : "报告上传失败", "error");
    } finally {
      setUploading(false);
    }
  }
  return <section className="panel assessment-attachment-report">
    <h2>实验报告</h2>
    <p>{data.redo_until ? "补做截止" : "提交截止"} {formatDateTime(data.deadline)}</p>
    {!readOnly && data.status === "RETURNED" && <p role="status">教师已退回，请在补做截止前重交。</p>}
    {requirements && <div className="assessment-guidance-text">{requirements}</div>}
    {data.template
      ? <div className="assessment-report-template"><span>教师模板 · {data.template.file_name}</span>
        <AssetActions assetId={data.template.asset_id} title={data.template.file_name} /></div>
      : !data.direct_assessment && <p className="subtle">教师尚未上传报告模板。</p>}
    {data.attachment && <div className="assessment-report-template">
      <span>当前附件 · {data.attachment.file_name}{data.submitted_at && ` · ${formatDateTime(data.submitted_at)}`}</span>
      <AssetActions assetId={data.attachment.asset_id} title={data.attachment.file_name} />
    </div>}
    {data.score != null && <p>报告成绩 {data.score} / {data.max_score}</p>}
    {data.score_cap < Number(data.max_score) && <p className="subtle">本次报告评分上限 {data.score_cap} 分。</p>}
    {data.feedback && <p>教师评语 · {data.feedback}</p>}
    {data.released_at && data.attachment && data.status === "GRADED" && <>
      {data.comments?.length ? <ol aria-label="教师批注">{data.comments.map((comment, index) =>
        <li key={index}>第 {comment.paragraph} 段 · {comment.text}</li>)}</ol> : null}
      <p>{data.signer} · {formatDateTime(data.released_at)}</p>
      <div className="asset-actions">
        <a className="btn" href={labAssessmentApi.reviewedReportUrl(taskId, true)} target="_blank" rel="noopener noreferrer">预览已批阅 Word</a>
        <a className="btn" href={labAssessmentApi.reviewedReportUrl(taskId)}>下载已批阅 Word</a>
      </div>
    </>}
    {!readOnly && data.editable && <form ref={form} className="assessment-report-upload" onSubmit={(event) => { event.preventDefault(); void upload(); }}>
      <label>{data.direct_assessment ? "Word 报告" : "报告附件"}<input type="file"
        accept={data.direct_assessment ? ".docx" : ".pdf,.docx,.md,.txt"} disabled={uploading}
        onChange={(event) => {
          uploadKey.current = undefined;
          setFile(event.currentTarget.files?.[0] ?? null);
        }} /></label>
      <button type="submit" className="btn primary" disabled={!file || uploading}>
        {uploading ? "正在上传和扫描附件…" : data.direct_assessment ? (data.attachment ? "替换并保存报告" : "上传并保存报告") : data.attachment ? "替换并提交报告" : "提交报告"}
      </button>
    </form>}
  </section>;
}
