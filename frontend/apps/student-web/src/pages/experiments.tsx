import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { keys } from "@edu/query-keys";
import { DataTable, FilterBar, PageHeader, Panel, RequestStateView, StatusBadge } from "@edu/ui";
import { formatDateTime, studentTaskAccess, studentTaskStatus, taskStatusTone } from "@/lib/task-format";
import { listStudentTasks } from "@/lib/student-tasks";
import { TaskExtension } from "@/components/task-extension";

const STATUS_FILTERS = [
  { value: "all", label: "全部状态" },
  { value: "ASSIGNED", label: "待开始" },
  { value: "READY", label: "已准备" },
  { value: "IN_PROGRESS", label: "进行中" },
  { value: "REPORT_DRAFT", label: "报告草稿" },
  { value: "COMPLETED", label: "已完成" },
  { value: "closed", label: "已截止" },
  { value: "REJECTED", label: "需修改" },
  { value: "FAILED", label: "需处理" },
];

export function Experiments() {
  const [status, setStatus] = useState("all");
  const [search, setSearch] = useState("");

  const apiStatus = status === "all" || status === "closed" ? null : status;
  const tasks = useQuery({
    queryKey: keys.tasks({ status: apiStatus }),
    queryFn: () => listStudentTasks(apiStatus ? { status: apiStatus } : {}),
  });

  const rows = useMemo(() => {
    const query = search.trim().toLowerCase();
    return (tasks.data?.rows ?? [])
      .filter((task) => !query || task.title.toLowerCase().includes(query))
      .filter((task) => {
        if (status === "all") return true;
        if (status !== "closed") return studentTaskStatus(task) !== "已截止";
        const access = studentTaskAccess(task);
        return access.label === "查看答卷" && !access.href.endsWith("/assessment");
      });
  }, [tasks.data, search, status]);

  return (
    <>
      <PageHeader title="我的实验" actions={<Link className="btn" to="/courses">返回教学班</Link>} />
      <Panel>
        <FilterBar
          search={{ value: search, onChange: setSearch, label: "搜索实验任务", placeholder: "按名称搜索" }}
          selects={[{ label: "状态", value: status, onChange: setStatus, options: STATUS_FILTERS }]}
        />
        <RequestStateView
          loading={tasks.isLoading}
          error={tasks.error}
          onRetry={() => void tasks.refetch()}
          empty={!rows.length}
          emptyState={(
            <div className="state-block">
              {search.trim() || status !== "all" ? <strong>没有符合筛选条件的实验</strong> : <>
                <strong>暂无实验任务</strong>
                <p>实验发布后会出现在这里。</p>
                <Link className="btn" to="/courses">查看我的课程</Link>
              </>}
            </div>
          )}
        >
          <div className="section" style={{ marginTop: 4 }}>
            <DataTable
              rows={rows}
              rowKey={(task) => task.public_id}
              empty={undefined}
              columns={[
                {
                  key: "title", header: "任务", render: (task) => (
                    <div>
                      <Link className="task-title" to={studentTaskAccess(task).href}>{task.title}</Link>
                      <small style={{ display: "block" }}>{task.template_name ?? task.template_version_id}</small>
                    </div>
                  ),
                },
                { key: "progress", header: "完成度", width: 130, render: (task) => (
                  <div style={{ minWidth: 110 }}>
                    <div className="progress"><span style={{ width: `${task.progress}%` }} /></div>
                    <small style={{ display: "block", marginTop: 3 }}>{task.progress}%</small>
                  </div>
                ) },
                { key: "deadline", header: "截止", render: (task) => formatDateTime(task.effective_deadline) },
                { key: "status", header: "状态", render: (task) => (
                  <StatusBadge tone={taskStatusTone(task.status)}>{studentTaskStatus(task)}</StatusBadge>
                ) },
                {
                  key: "actions", header: "", align: "right", width: 280, render: (task) => {
                    const action = studentTaskAccess(task);
                    return <div style={{ display: "flex", justifyContent: "flex-end", flexWrap: "wrap", gap: 8 }}>
                      <TaskExtension task={task} />
                      <Link className={`btn sm${action.taking ? " primary" : ""}`} to={action.href}>{action.label}</Link>
                    </div>;
                  },
                },
              ]}
            />
          </div>
        </RequestStateView>
      </Panel>
    </>
  );
}
