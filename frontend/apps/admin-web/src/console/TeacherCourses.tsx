import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { request } from "@edu/auth-client";
import { taughtBy, type Account, type Course } from "./api";
import { CourseImport } from "./CourseImport";
import { ErrorState, List, Status } from "./ui";
import { date } from "./format";

interface Member {
  public_id: string;
  student_id: string;
  student_name: string;
  student_number?: string | null;
  account_status: string;
  activated_at?: string;
}

export function TeacherCourses({ teacher, courses, onAccount, refresh }: {
  teacher: Account;
  courses: Course[];
  onAccount: (id: string) => void;
  refresh: () => void;
}) {
  const [params, setParams] = useSearchParams();
  const courseId = params.get("course") ?? "";
  const termId = params.get("term") ?? "";
  const taught = courses.filter((course) => taughtBy(course, teacher.public_id));
  const selected = taught.find((course) => course.public_id === courseId);
  const terms = [...new Map(taught.filter((course) => course.term_id)
    .map((course) => [course.term_id!, course.term_name || course.term_id!])).entries()];
  const update = (changes: Record<string, string>) => setParams((current) => {
    const next = new URLSearchParams(current);
    for (const [key, value] of Object.entries(changes)) {
      if (value) next.set(key, value); else next.delete(key);
    }
    return next;
  });
  const memberPath = `/platform/courses/${courseId}/members`;
  const members = useQuery({
    queryKey: ["admin-console", memberPath],
    queryFn: ({ signal }) => request<{ members: Member[] }>(memberPath, { signal }).then((r) => r.data.members),
    enabled: Boolean(selected),
  });

  return <div className="teacher-course-detail">
    <nav className="roster-breadcrumb" aria-label="教师课程导航">
      <button className="link" onClick={() => setParams({})}>教师列表</button>
      <span aria-hidden="true">/</span>
      <button className="link" disabled={!courseId} onClick={() => update({ course: "", job: "" })}>
        {teacher.display_name}的课程
      </button>
      {courseId && <><span aria-hidden="true">/</span><span>{selected?.title || "课程不存在"}</span></>}
    </nav>
    {courseId && !selected ? <p className="empty">该课程不在此教师的授课列表中，请返回课程列表重新选择。</p> : selected ? <>
      <div className="roster-heading">
        <div><h2>{selected.title}</h2><p className="muted">{selected.code} · {selected.term_name || "未设置学期"} · {teacher.display_name}</p></div>
        <Status value={selected.status} />
      </div>
      {selected.status !== "PUBLISHED"
        ? <p className="muted">仅已发布且开放入班的课程可导入新成员；当前课程保留学生名单查询。</p>
        : <CourseImport key={`import-${courseId}`} courseId={courseId} onComplete={() => { refresh(); void members.refetch(); }} />}
      {members.isPending ? <p role="status">正在加载学生名单</p>
        : members.error ? <ErrorState error={members.error} retry={() => void members.refetch()} />
          : <List key={courseId} rows={members.data ?? []}
            text={(row) => `${row.student_name} ${row.student_number ?? ""} ${row.student_id}`}
            placeholder="搜索本课程学生姓名或学号" headings={["学生", "学号", "账号状态", "入班时间", "操作"]}
            tableClassName="roster-table" render={(row) => <tr key={row.public_id}>
              <td data-label="学生"><strong>{row.student_name}</strong></td>
              <td data-label="学号" className="mono">{row.student_number || "—"}</td>
              <td data-label="账号状态"><Status value={row.account_status} /></td>
              <td data-label="入班时间">{date(row.activated_at)}</td>
              <td data-label="操作" className="actions"><button className="link" onClick={() => onAccount(row.student_id)}>
                {row.account_status === "ACTIVE" ? "禁用账号" : "恢复账号"}
              </button></td>
            </tr>} />}
    </> : <>
      <div className="roster-heading"><div><h2>{teacher.display_name}的课程</h2><p className="muted">选择课程查看学生名单和批量导入。</p></div>
        <label>学期 <select value={termId} onChange={(e) => update({ term: e.target.value })}>
          <option value="">全部学期</option>{terms.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select></label>
      </div>
      <List key={termId} rows={taught.filter((course) => !termId || course.term_id === termId)}
        text={(course) => `${course.title} ${course.code} ${course.term_name ?? ""}`}
        states={[["PUBLISHED", "已发布"], ["DRAFT", "草稿"], ["CLOSED", "已关闭"], ["ARCHIVED", "已归档"]]}
        state={(course) => course.status} placeholder="搜索课程名称或课程代码"
        headings={["课程", "学期", "学生人数", "状态", "操作"]} tableClassName="teacher-courses-table"
        render={(course) => <tr key={course.public_id}>
          <td data-label="课程"><div className="roster-identity"><button className="link course-title" onClick={() => update({ course: course.public_id, job: "" })}>{course.title}</button><span className="mono muted">{course.code}</span></div></td>
          <td data-label="学期">{course.term_name || "—"}</td>
          <td data-label="学生人数" className="num">{course.active_enrollment_count}</td>
          <td data-label="状态"><Status value={course.status} /></td>
          <td data-label="操作" className="actions"><button className="link" onClick={() => update({ course: course.public_id, job: "" })}>查看学生名单</button></td>
        </tr>} />
    </>}
  </div>;
}
