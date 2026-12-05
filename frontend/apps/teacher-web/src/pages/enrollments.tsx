import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useParams } from "react-router-dom";
import { teachingApi } from "@edu/api-client";
import type { Enrollment } from "@edu/api-client";
import { keys } from "@edu/query-keys";
import {
  Button, ConfirmDialog, DataTable, Metric, Modal, Panel,
  RequestStateView, StatusBadge, useToast,
} from "@edu/ui";
import { DirectInvite } from "@/components/direct-invite";
import { ENROLLMENT_STATUS_LABEL, apiErrorMessage, formatDateTime } from "@/lib/format";
import { allPages } from "@/lib/all-pages";
import { copyText } from "@/lib/clipboard";

const sections = [
  ["roster", "已入班"], ["requests", "入班申请"], ["add", "添加学生"], ["stats", "入班统计"],
] as const;

const importErrors: Record<string, string> = {
  USER_NOT_FOUND: "未找到对应学生账号",
  STUDENT_UNAVAILABLE: "账号不可用或不是学生账号",
  IDENTITY_REQUIRED: "缺少学号、邮箱或用户名",
  IDENTITY_MISMATCH: "学号、邮箱或用户名不一致",
  INVALID_STUDENT_NUMBER: "学号格式不正确",
  DUPLICATE_STUDENT_NUMBER: "名单中学号重复",
  STUDENT_NAME_REQUIRED: "创建学生账号需要有效姓名",
  ENROLLMENT_CAPACITY_FULL: "课程名额已满",
};

export function Enrollments({ initialSection = "roster" }: { initialSection?: "roster" | "requests" }) {
  const { courseId = "" } = useParams();
  const toast = useToast();
  const client = useQueryClient();
  const [section, setSection] = useState<typeof sections[number][0]>(initialSection);
  const [status, setStatus] = useState("PENDING");
  const [search, setSearch] = useState("");
  const [reviewTarget, setReviewTarget] = useState<Enrollment | null>(null);
  const [note, setNote] = useState("");
  const [removeTarget, setRemoveTarget] = useState<Enrollment | null>(null);
  const [importJobId, setImportJobId] = useState<string | null>(null);
  const [submittedJobId, setSubmittedJobId] = useState<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const enrollments = useQuery({
    queryKey: keys.teachingEnrollments(courseId, { status: status === "ALL" ? null : status }),
    queryFn: () => teachingApi.enrollments(courseId, { status: status === "ALL" ? undefined : status, page: 1 }),
  });
  const roster = useQuery({
    queryKey: keys.teachingEnrollments(courseId, { status: "ACTIVE", scope: "roster" }),
    queryFn: () => allPages((page) => teachingApi.enrollments(courseId, { status: "ACTIVE", page })),
  });
  const course = useQuery({ queryKey: keys.teachingCourse(courseId), queryFn: () => teachingApi.course(courseId) });
  const importHistory = useQuery({ queryKey: keys.importJob(courseId, "history"), queryFn: () => teachingApi.imports.list(courseId), enabled: section === "add" });
  const importJob = useQuery({
    queryKey: [keys.importJob(courseId, importJobId ?? ""), "poll"],
    queryFn: () => teachingApi.imports.get(courseId, importJobId ?? ""),
    enabled: Boolean(importJobId),
    refetchInterval: (query) => {
      const status = query.state.data?.status;
      return status && (["SUBMITTED", "PENDING", "PRECHECKING", "RUNNING"].includes(status)
        || (status === "READY" && submittedJobId === importJobId)) ? 2000 : false;
    },
  });
  useEffect(() => {
    if (importJob.data?.status === "COMPLETED") {
      void client.invalidateQueries({ queryKey: keys.teachingEnrollments(courseId) });
      void client.invalidateQueries({ queryKey: keys.teachingCourses() });
    }
  }, [client, courseId, importJob.data?.status]);

  const rows = useMemo(() => {
    const query = search.trim().toLowerCase();
    return (enrollments.data?.rows ?? []).filter((row) =>
      !query || row.student_name.toLowerCase().includes(query) || row.student_number?.toLowerCase().includes(query));
  }, [enrollments.data, search]);

  const pendingCount = (enrollments.data?.rows ?? []).filter((row) => row.status === "PENDING").length;
  const approvedCount = course.data?.active_enrollment_count ?? 0;
  const monthApplications = useMemo(() => {
    const now = new Date();
    const prefix = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
    return ((enrollments.data?.rows ?? []) as Enrollment[]).filter(
      (row) => typeof row.applied_at === "string" && row.applied_at.startsWith(prefix),
    ).length;
  }, [enrollments.data]);

  const capacity = course.data?.capacity ?? null;
  const used = course.data?.active_enrollment_count ?? approvedCount;
  const refreshMembers = () => {
    void client.invalidateQueries({ queryKey: keys.teachingEnrollments(courseId) });
    void client.invalidateQueries({ queryKey: keys.teachingCourses() });
  };

  const review = useMutation({
    mutationFn: (input: { target: Enrollment; decision: "approve" | "reject" }) =>
      teachingApi.reviewEnrollment(courseId, input.target.public_id,
        { decision: input.decision, decision_note: note || undefined },
        input.target.row_version),
    onSuccess: (_data, input) => {
      toast.notify(input.decision === "approve" ? "已通过选课申请" : "已拒绝选课申请");
      setReviewTarget(null);
      setNote("");
      refreshMembers();
    },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const remove = useMutation({
    mutationFn: (target: Enrollment) =>
      teachingApi.reviewEnrollment(courseId, target.public_id,
        { decision: "reject", decision_note: "教师移除学生" },
        target.row_version),
    onSuccess: () => {
      toast.notify("已提交移除检查");
      setRemoveTarget(null);
      refreshMembers();
    },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const runImportPrecheck = useMutation({
    mutationFn: (file: File) => {
      const body = new FormData(); body.append("file", file);
      return teachingApi.imports.precheck(courseId, body);
    },
    onSuccess: (job) => {
      setImportJobId(job.public_id ?? job.job_id);
      void importHistory.refetch();
      toast.notify("导入预检已提交，正在处理");
    },
    onError: (error) => toast.notify(apiErrorMessage(error), "error"),
  });

  const executeImport = useMutation({ mutationFn: () => teachingApi.imports.execute(courseId, importJobId!),
    onSuccess: () => { setSubmittedJobId(importJobId); void importJob.refetch(); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error") });
  const renewCode = useMutation({ mutationFn: (rowNo: number) => teachingApi.imports.renewActivation(courseId, importJobId!, rowNo),
    onSuccess: () => { void importJob.refetch(); toast.notify("新激活码已生成"); },
    onError: (error) => toast.notify(apiErrorMessage(error), "error") });
  const job = importJob.data;
  const jobStatus = job?.status;
  const prechecking = runImportPrecheck.isPending || importJob.isLoading ||
    jobStatus === "PRECHECKING" || jobStatus === "PENDING" || jobStatus === "SUBMITTED";
  const importing = executeImport.isPending || jobStatus === "RUNNING" ||
    (jobStatus === "READY" && submittedJobId === importJobId);
  const importRows = job?.items?.filter(item => item.error_code) ?? [];

  return (
    <div className="rail">
      <div className="course-actions" role="group" aria-label="名单视图">
        {sections.map(([id, label]) => <button key={id} className="btn sm" type="button" aria-pressed={section === id}
          onClick={() => { setSection(id); setSearch(""); }}>{label}</button>)}
      </div>
      {section === "requests" && <Panel title={<><h2>入班申请</h2><span className="small">{course.data?.pending_enrollments ?? pendingCount} 人待审</span></>}
        actions={(
          <>
            <button type="button" className={`btn sm${status === "PENDING" ? " primary" : ""}`} onClick={() => setStatus("PENDING")}>待审核</button>
            <button type="button" className={`btn sm${status === "ALL" ? " primary" : ""}`} onClick={() => setStatus("ALL")}>全部状态</button>
          </>
        )}>
        <RequestStateView
          loading={enrollments.isLoading}
          error={enrollments.error}
          onRetry={() => void enrollments.refetch()}
          empty={!rows.length}
          emptyState={(
            <div className="state-block">
              <strong>暂无选课记录</strong>
              <p>{status === "PENDING" ? "当前没有待审核申请。" : "学生提交申请后会出现在这里。"}</p>
            </div>
          )}
        >
          <div style={{ display: "flex", gap: 10, alignItems: "center", marginBottom: 10, flexWrap: "wrap" }}>
            <input className="field" style={{ maxWidth: 230 }} type="search"
              placeholder="按学生姓名或学号搜索" aria-label="搜索学生"
              value={search} onChange={(event) => setSearch(event.target.value)} />
            <span className="subtle" style={{ marginLeft: "auto" }}>{rows.length} 条记录</span>
          </div>
          {status === "PENDING" ? <ul className="work-list roster-requests">
            {rows.map((row) => <li key={row.public_id} className="work-row">
              <span><strong>{row.student_name}</strong>
                <span className="small">{formatDateTime(row.applied_at)}{row.application_message ? ` · ${row.application_message}` : ""}</span></span>
              <button type="button" className="btn" onClick={() => setReviewTarget(row)}>批准入班</button>
            </li>)}
          </ul> : <DataTable
            rows={rows}
            rowKey={(row: Enrollment) => row.public_id}
            columns={[
              { key: "student", header: "学生", render: (row: Enrollment) => <strong>{row.student_name}</strong> },
              { key: "course", header: "课程", render: (row: Enrollment) => row.course_title ?? row.course_code ?? "—" },
              { key: "message", header: "申请说明", render: (row: Enrollment) => row.application_message || "—" },
              { key: "applied", header: "申请时间", render: (row: Enrollment) => formatDateTime(row.applied_at) },
              {
                key: "status", header: "状态", render: (row: Enrollment) => (
                  <StatusBadge tone={row.status === "ACTIVE" || row.status === "APPROVED" ? "good" : row.status === "PENDING" ? "warn" : "neutral"}>
                    {ENROLLMENT_STATUS_LABEL[row.status] ?? row.status}
                  </StatusBadge>
                ),
              },
              {
                key: "actions", header: "操作", align: "right", render: (row: Enrollment) => (
                  <div className="table-actions">
                    {row.status === "PENDING"
                      ? <>
                        <button type="button" className="btn sm primary" onClick={() => { setReviewTarget(row); }}>通过</button>
                        <button type="button" className="btn sm" onClick={() => { setReviewTarget(row); }}>拒绝</button>
                      </>
                      : <button type="button" className="btn sm" onClick={() => setRemoveTarget(row)}>移除</button>}
                  </div>
                ),
              },
            ]}
          />}
        </RequestStateView>
      </Panel>}

      {section === "roster" && <section className="panel agenda-panel">
        <div className="panel-head"><div><h2>已入班学生</h2><p className="small">{course.data?.active_enrollment_count ?? "—"} 名学生</p></div>
        </div>
        <RequestStateView loading={roster.isPending} error={roster.error} onRetry={() => void roster.refetch()}
          empty={!roster.data?.length} emptyState={<p className="empty">本班还没有学生。</p>}>
          <input className="field" type="search" aria-label="搜索学生名单" placeholder="按姓名或学号搜索" value={search} onChange={(event) => setSearch(event.target.value)} />
          <DataTable rows={(roster.data ?? []).filter(row => !search.trim() || `${row.student_name} ${row.student_number ?? ""}`.toLowerCase().includes(search.trim().toLowerCase()))} rowKey={(row: Enrollment) => row.public_id} columns={[
            { key: "name", header: "姓名", render: (row: Enrollment) => <strong>{row.student_name}</strong> },
            { key: "number", header: "学号", render: (row: Enrollment) => row.student_number || "—" },
            { key: "class", header: "专业班级", render: (row: Enrollment) => row.administrative_class || "—" },
            { key: "joined", header: "入班时间", render: (row: Enrollment) => formatDateTime(row.activated_at) },
            { key: "action", header: "操作", align: "right", render: (row: Enrollment) =>
              <button type="button" className="text-button" onClick={() => setRemoveTarget(row)}>移除</button> },
          ]} />
        </RequestStateView>
      </section>}
      {section === "add" && <>
      <input ref={fileInputRef} type="file" accept=".csv,.xlsx,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" hidden onChange={(event) => {
        const file = event.target.files?.[0];
        if (file) runImportPrecheck.mutate(file);
        event.target.value = "";
      }} />
      <DirectInvite courseId={courseId} onAdded={refreshMembers} />
      <Panel title={<h2>学生导入</h2>} actions={<Button size="sm" disabled={prechecking || importing}
        onClick={() => fileInputRef.current?.click()}>选择文件</Button>}>
        <p className="subtle">支持 .xlsx 或 UTF-8 CSV。学生注册时填写并绑定学号，导入已有账号只需提供“学号”列。提供姓名和学号可为未注册的学生建号并入班。</p>
        {Boolean(importHistory.data?.length) && <label className="form-label">最近的名单导入
          <select className="field" value={importJobId ?? ""} disabled={prechecking || importing}
            onChange={event => setImportJobId(event.target.value || null)}>
            <option value="">选择导入记录</option>
            {importHistory.data?.map(item => <option key={item.public_id} value={item.public_id}>{item.filename || "学生名单"}</option>)}
          </select>
        </label>}
        {prechecking && <p role="status">正在预检名单…</p>}
        {importing && <p role="status">正在导入学生…</p>}
        {importJob.isError && <p role="alert">无法读取导入结果。 <Button size="sm" onClick={() => void importJob.refetch()}>重试</Button></p>}
        {(jobStatus === "FAILED" || jobStatus === "PRECHECK_FAILED") && <p role="alert">名单处理失败，请重新选择文件。</p>}
        {jobStatus === "READY" && !importing && <>
          <p>共 {job?.summary?.total ?? 0} 人，可导入 {job?.summary?.valid ?? 0} 人。</p>
          {job?.summary?.create != null && <p>已有账号 {job.summary.existing ?? 0} 人，待创建账号 {job.summary.create} 人。</p>}
          <Button disabled={!job?.summary?.valid} onClick={() => executeImport.mutate()}>确认导入有效学生</Button>
        </>}
        {jobStatus === "COMPLETED" && <p role="status">导入结束：成功 {job?.summary?.succeeded ?? 0} 人，失败 {job?.summary?.failed ?? 0} 人。 <Button size="sm" onClick={() => { setSection("roster"); setSearch(""); }}>查看已入班</Button></p>}
        {jobStatus === "COMPLETED" && Boolean(job?.summary?.created) && <details>
          <summary>新建 {job?.summary?.created} 个账号 · 查看激活码</summary>
          <p className="subtle">请单独发给对应学生，不要转发整份名单。激活码有效期为 7 天。</p>
          <ul>{job?.items?.filter(item => item.activation_expires_at).map(item => <li key={item.row_no}>
            {item.student_name} · {item.student_number}{" "}
            {item.activation_code ? <Button size="sm" aria-label={`复制 ${item.student_name} 的激活码`} onClick={async () => {
              const copied = await copyText(item.activation_code!);
              toast.notify(copied ? "激活码已复制" : "复制失败，请手动选中激活码复制", copied ? "default" : "error");
            }}>复制激活码</Button> : item.activation_can_renew ? <Button size="sm" disabled={renewCode.isPending}
              onClick={() => renewCode.mutate(item.row_no)}>重新生成激活码</Button> : <small>已使用或已失效</small>}
            {item.activation_code && <div><code style={{ overflowWrap: "anywhere" }}>{item.activation_code}</code>
              <small> · {formatDateTime(item.activation_expires_at)} 到期</small></div>}
          </li>)}</ul>
        </details>}
        {importRows.some(item => item.error_code === "USER_NOT_FOUND") && <p>未匹配到账号的学生，请检查学号和姓名后重新上传。</p>}
        {importRows.length > 0 && <details><summary>查看 {importRows.length} 条未通过记录</summary>
          <ul>{importRows.map(item => <li key={item.row_no}>第 {item.row_no} 行：{importErrors[item.error_code ?? ""] ?? item.error_code}</li>)}</ul>
        </details>}
      </Panel>
      </>}
      {section === "stats" && <Panel><div className="metric-strip">
          <Metric label="待审核" value={String(course.data?.pending_enrollments ?? pendingCount)} icon="user" />
          <Metric label="已通过" value={String(approvedCount)} icon="users" />
          <Metric label="本月申请" value={String(monthApplications)} icon="trending-up" sub="按当前申请列表统计" />
          <Metric label="课程容量" value={capacity ? `${Math.min(used, capacity)} / ${capacity}` : `${used} 人已加入`} icon="gauge" />
      </div></Panel>}

      <Modal open={reviewTarget != null} onClose={() => setReviewTarget(null)} eyebrow="选课审核"
        title={reviewTarget ? `审核 ${reviewTarget.student_name} 的申请` : "审核"}
        actions={(
          <>
            <Button onClick={() => setReviewTarget(null)}>取消</Button>
            <Button variant="danger" disabled={review.isPending}
              onClick={() => { if (reviewTarget) review.mutate({ target: reviewTarget, decision: "reject" }); }}>
              拒绝
            </Button>
            <Button variant="primary" disabled={review.isPending}
              onClick={() => { if (reviewTarget) review.mutate({ target: reviewTarget, decision: "approve" }); }}>
              {review.isPending ? "处理中…" : "通过"}
            </Button>
          </>
        )}>
        {reviewTarget ? (
          <>
            <p className="subtle">申请说明：{reviewTarget.application_message || "（未填写）"}</p>
            <label className="form-label" htmlFor="review-note">审核备注 <span>选填</span></label>
            <textarea id="review-note" className="field" rows={2} value={note} onChange={(event) => setNote(event.target.value)} />
          </>
        ) : null}
      </Modal>

      <ConfirmDialog
        open={removeTarget != null}
        onClose={() => setRemoveTarget(null)}
        onConfirm={() => { if (removeTarget) remove.mutate(removeTarget); }}
        title="移除学生选课？"
        eyebrow="选课管理"
        tone="danger"
        busy={remove.isPending}
        confirmLabel="确认移除"
        description={(
          <>
            <p>将移除 <strong>{removeTarget?.student_name}</strong> 的选课记录。</p>
            <p className="subtle">若学生仍有进行中的实验任务，后端会返回检查失败原因，不会静默删除。</p>
          </>
        )}
      />
    </div>
  );
}
