import { request } from "@edu/auth-client";

export interface Account {
  student_number?: string | null;
  registration_role?: string;
  public_id: string;
  display_name: string;
  username: string;
  email: string;
  account_status: string;
  row_version: number;
}
export interface Role {
  public_id: string;
  user_id: string;
  display_name: string;
  status: string;
  row_version: number;
  user_row_version?: number;
  reason?: string;
}
export interface Course {
  public_id: string;
  title: string;
  code: string;
  owner_id: string;
  owner_name: string;
  teaching_staff_ids?: string[];
  term_id?: string;
  term_name?: string;
  status: string;
  summary: string;
  description: string;
  active_enrollment_count: number;
  teaching_start: string | null;
  teaching_end: string | null;
  row_version: number;
}
export interface Image {
  public_id: string;
  registry: string;
  repository: string;
  display_name?: string;
  display_tag: string;
  digest: string;
  scan_status: string;
  approval_status: string;
  row_version: number;
}
export interface Runtime {
  public_id: string;
  name: string;
  code: string;
  driver: string;
  status: string;
  health_status: string;
  capacity_cpu_millicores: number;
  available_cpu_millicores: number;
  capacity_memory_mb: number;
  available_memory_mb: number;
  last_health_at?: string;
  usage?: {
    status: string;
    sampled_at?: string;
    cpu_percent?: number | null;
    memory_percent?: number | null;
    memory_used_mb?: number;
    memory_total_mb?: number;
    cpu_total_cores?: number;
  };
}
export interface ResourceProfile {
  public_id: string;
  code: string;
  name: string;
  runtime_type: string;
  status: string;
  cpu_millicores: number;
  memory_mb: number;
  disk_gb: number;
  network_mode: string;
  row_version: number;
}
export interface Audit {
  id: string;
  occurred_at: string;
  actor: string;
  action: string;
  target: string;
  result: string;
  trace_id: string;
}
export interface Overview {
  runtime?: { runs?: Record<string, number>; grades?: Record<string, number>; status?: string; error_code?: string; trace_id?: string; drivers?: Array<{ code: string; driver: string; status: string; error_code?: string }> };
  logs?: { status?: string };
  alerts?: { code: string; message: string; severity: string }[];
}

// Fetch every server page before applying local role filters; never label a partial page as a platform total.
export async function listAll<T>(
  path: string,
  signal?: AbortSignal,
): Promise<T[]> {
  const rows: T[] = [];
  for (let page = 1; ; page++) {
    const response = await request<T[]>(path, {
      query: { page, page_size: 100 },
      signal,
    });
    rows.push(...response.data);
    const total = response.meta.total;
    if (
      typeof total === "number"
        ? rows.length >= total
        : response.data.length < 100
    )
      return rows;
    if (!response.data.length || page >= 1000)
      throw new Error("列表加载不完整，请缩小查询范围后重试");
  }
}

export function splitAccounts(
  users: Account[],
  teachers: Role[],
  admins: Role[],
) {
  const teacherIds = new Set(teachers.map((role) => role.user_id));
  const adminIds = new Set(admins.map((role) => role.user_id));
  return {
    teachers: users.filter((user) => teacherIds.has(user.public_id)),
    students: users.filter(
      (user) =>
        user.registration_role !== "TEACHER" &&
        !teacherIds.has(user.public_id) && !adminIds.has(user.public_id),
    ),
  };
}

export function measuredUsage(runtime: Runtime, metric: "cpu" | "memory", now = Date.now()) {
  const measurement = runtime.usage;
  const sampled = Date.parse(measurement?.sampled_at ?? "");
  if (runtime.status !== "ENABLED" || runtime.health_status !== "HEALTHY" ||
    !measurement || !["AVAILABLE", "PARTIAL"].includes(measurement.status) ||
    !Number.isFinite(sampled) || now - sampled > 120_000 || sampled > now + 10_000) return null;
  const value = metric === "cpu" ? measurement.cpu_percent : measurement.memory_percent;
  return typeof value === "number" && Number.isFinite(value)
    ? Math.max(0, Math.min(100, value)) : null;
}

export function taughtBy(course: Course, teacherId: string) {
  return course.teaching_staff_ids
    ? course.teaching_staff_ids.includes(teacherId)
    : course.owner_id === teacherId;
}

export function usage(total?: number, available?: number) {
  if (total == null || available == null || total <= 0) return null;
  return Math.max(
    0,
    Math.min(100, Math.round(((total - available) / total) * 100)),
  );
}

export function imageAddress(value: string) {
  const address = value
    .trim()
    .replace(/^https?:\/\//, "")
    .replace(/\/$/, "");
  const slash = address.indexOf("/");
  if (slash <= 0 || slash === address.length - 1 || /\s|@|[?#]/.test(address))
    throw new Error(
      "请输入包含仓库和路径的镜像地址，不含标签、digest 或查询参数",
    );
  const registry = address.slice(0, slash),
    repository = address.slice(slash + 1);
  if (repository.includes(":")) throw new Error("版本请填写在版本字段中");
  return { registry, repository };
}
