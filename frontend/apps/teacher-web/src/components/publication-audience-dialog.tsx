import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { teachingApi, type Enrollment } from "@edu/api-client";
import { Button, EmptyState, Modal, RequestStateView } from "@edu/ui";
import { allPages } from "@/lib/all-pages";

export function PublicationAudienceDialog({ courseId, open, busy, onClose, onConfirm }: {
  courseId: string;
  open: boolean;
  busy?: boolean;
  onClose: () => void;
  onConfirm: (enrollmentIds: string[]) => void;
}) {
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [search, setSearch] = useState("");
  const enrollments = useQuery({
    queryKey: ["course-active-enrollments", courseId],
    queryFn: () => allPages((page) => teachingApi.enrollments(courseId, { status: "ACTIVE", page })),
    enabled: open,
  });
  const students = (enrollments.data ?? []).filter(item => item.status === "ACTIVE");
  const selected = new Set(selectedIds);
  const selectedStudents = students.filter(item => selected.has(item.public_id));
  const visible = students.filter((item) =>
    `${item.student_name} ${item.student_number ?? ""} ${item.student_id}`
      .toLocaleLowerCase().includes(search.trim().toLocaleLowerCase()),
  );
  const allSelected = students.length > 0 && selectedStudents.length === students.length;
  const allVisibleSelected = visible.length > 0 && visible.every(item => selected.has(item.public_id));
  const someVisibleSelected = visible.some(item => selected.has(item.public_id));
  const locked = busy || !enrollments.isSuccess || enrollments.isFetching;

  useEffect(() => {
    if (open) { setSelectedIds([]); setSearch(""); }
  }, [open, courseId]);

  return <Modal open={open} onClose={() => { if (!busy) onClose(); }} title="选择实验学生" wide actions={<>
    <Button disabled={busy} onClick={onClose}>取消</Button>
    <Button variant="primary" disabled={locked || !selectedStudents.length} onClick={() => onConfirm(selectedStudents.map(item => item.public_id))}>
      {busy ? "发布中…" : `发布给 ${selectedStudents.length} 名学生`}
    </Button>
  </>}>
    <p className="subtle">选择本教学班的在读学生。只有选中的学生会收到这次实验。</p>
    <div className="batch-toolbar">
      <span>已选 {selectedStudents.length} / {students.length} 人</span>
      <Button disabled={!students.length || locked} onClick={() => setSelectedIds(allSelected ? [] : students.map((item) => item.public_id))}>
        {allSelected ? "取消全选" : "一键全选"}
      </Button>
    </div>
    <input className="field" aria-label="搜索学生" placeholder="搜索姓名、学号" value={search} disabled={busy} onChange={(event) => setSearch(event.target.value)} />
    {search.trim() && <p className="subtle">表头勾选只选择当前搜索结果；“一键全选”选择全部在读学生。</p>}
    <RequestStateView loading={enrollments.isPending} error={enrollments.error}
      onRetry={() => void enrollments.refetch()} empty={!students.length}
      emptyState={<EmptyState title="当前教学班没有在读学生" />}>
      <div className="table-wrap"><table className="table"><thead><tr>
        <th><input type="checkbox" aria-label={search.trim() ? "选择当前搜索结果" : "选择全部学生"}
          checked={allVisibleSelected} disabled={!visible.length || locked}
          ref={element => { if (element) element.indeterminate = someVisibleSelected && !allVisibleSelected; }}
          onChange={(event) => {
            const visibleIds = new Set(visible.map(item => item.public_id));
            setSelectedIds(previous => event.target.checked ? [...new Set([...previous, ...visibleIds])]
              : previous.filter(id => !visibleIds.has(id)));
          }} /></th>
        <th>学生</th><th>学号</th>
      </tr></thead><tbody>{visible.map((enrollment: Enrollment) => <tr key={enrollment.public_id}>
        <td><input type="checkbox" aria-label={`选择${enrollment.student_name}`} checked={selected.has(enrollment.public_id)} disabled={locked}
          onChange={(event) => setSelectedIds((previous) => event.target.checked
            ? [...previous, enrollment.public_id] : previous.filter((id) => id !== enrollment.public_id))} /></td>
        <td>{enrollment.student_name}</td><td>{enrollment.student_number || "—"}</td>
      </tr>)}</tbody></table></div>
      {!visible.length && <p className="subtle">没有匹配的学生。</p>}
    </RequestStateView>
  </Modal>;
}
