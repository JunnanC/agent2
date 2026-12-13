/**
 * 业务资源类型（对齐 docs/前端/前端开发与联调.md 第 7 章）。
 * 生成类型可用后（npm run generate:api），这里以本地宽松结构承载，最终以 schema 为准校验。
 */

import type { components } from "./generated/schema";

export type Portal = "USER" | "TEACHING" | "PLATFORM";
export type Iso8601 = string;

export interface ExtensionRequest {
  public_id: string;
  task_id: string;
  student_name: string;
  student_number: string;
  publication_title: string;
  created_at: Iso8601;
  requested_by: string;
  original_deadline: Iso8601;
  requested_deadline: Iso8601;
  reason: string;
  status: "PENDING" | "APPROVED" | "REJECTED" | "CANCELLED";
  effective_deadline: Iso8601 | null;
  row_version: number;
  decisions: Array<{ public_id: string; decision: "APPROVE" | "REJECT"; reason: string; created_at: Iso8601 }>;
}

export interface Me {
  student_number?: string | null;
  public_id: string;
  email: string;
  username: string;
  display_name: string;
  account_status: string;
  row_version: string;
  portal: Portal;
  eligible_portals: string[];
  teacher_qualification?: string | null;
  platform_admin_assignment?: Record<string, unknown> | null;
  permissions: string[];
  course_scopes?: Array<Record<string, unknown>>;
}

export interface PortalContext {
  user_role: "STUDENT" | "TEACHER" | "PLATFORM_ADMIN";
  current_term: { id: string; code: string; name: string; status: string };
  courses: Array<{ id: string; code: string; title: string; status: string; staff_role?: string; enrollment_role?: string }>;
}

export interface Course {
  public_id: string;
  code: string;
  title: string;
  summary?: string | null;
  description?: string | null;
  owner_name?: string;
  timetable_code?: string | null;
  term_id?: string;
  term_name?: string;
  status: string;
  visibility?: string;
  enrollment_mode: "OPEN" | "APPROVAL";
  capacity: number | null;
  active_enrollment_count: number;
  enrollment_start?: Iso8601 | null;
  enrollment_end?: Iso8601 | null;
  teaching_start?: Iso8601 | null;
  teaching_end?: Iso8601 | null;
  row_version: string;
}

export interface Enrollment {
  student_number?: string | null;
  administrative_class?: string;
  public_id: string;
  course_id: string;
  course_code?: string;
  course_title?: string;
  student_id: string;
  student_name: string;
  cycle_no?: number;
  status: "PENDING" | "ACTIVE" | "APPROVED" | "REJECTED" | "WITHDRAWN" | "DROPPED" | "REMOVED";
  application_message?: string | null;
  applied_at?: Iso8601 | null;
  reviewed_at?: Iso8601 | null;
  decision_note?: string | null;
  row_version: string;
  activated_at?: Iso8601 | null;
  ended_at?: Iso8601 | null;
  end_reason?: string | null;
  events?: Array<Record<string, unknown>>;
}

export interface CourseResourceSummary {
  course_id?: string;
  course_code?: string;
  limits: Record<string, number | null>;
  used: Record<string, number>;
  available: Record<string, number | null>;
  scaling_policy?: Record<string, unknown> | null;
  prewarm_active?: number;
}

export interface TimetableCalendar { starts_on: string; ends_on: string }
export interface AcademicCalendar extends TimetableCalendar {
  academic_year: number;
  semester: "第一学期" | "第二学期" | "短学期";
}
export interface TimetableTerm {
  public_id: string;
  code: string;
  name: string;
  calendar?: TimetableCalendar | null;
}

export interface TimetableClass {
  course_id: string;
  course_code: string;
  course_title: string;
  instructor_name: string;
}

export interface TimetableData {
  term: TimetableTerm;
  terms: TimetableTerm[];
  classes: TimetableClass[];
  total?: number;
  schedules: TimetableSchedule[];
}

export interface TimetableSchedule {
  starts_on?: string | null;
  ends_on?: string | null;
  source: "IMPORTED" | "PLATFORM";
  class_type: "TEACHING" | "EXTERNAL";
  course_id: string | null;
  course_code: string;
  course_title: string;
  term_id: string;
  weekday: number;
  start_period: number;
  end_period: number;
  week_start: number | null;
  week_end: number | null;
  week_parity: "ALL" | "ODD" | "EVEN";
  classroom: string;
  instructor_name: string;
}

export interface CourseScheduleWeeks {
  week_start: number;
  week_end: number;
  week_parity: "ALL" | "ODD" | "EVEN";
}

export interface CourseScheduleUpdate extends CourseScheduleWeeks {
  classroom?: string;
}

export interface CourseScheduleCreate extends CourseScheduleWeeks {
  weekday: number;
  start_period: number;
  end_period: number;
  classroom: string;
}

export type EditableCourseSchedule = TimetableSchedule & { public_id: string; row_version: number };

export interface CourseTimetableData {
  term: TimetableTerm;
  can_edit: boolean;
  schedules: EditableCourseSchedule[];
}

export interface TimetableImport {
  public_id: string;
  kind: "STUDENT" | "TEACHER";
  status: "MAPPING_REQUIRED" | "READY" | "RUNNING" | "COMPLETED" | "FAILED";
  filename: string;
  term_id: string;
  headers: string[];
  fields: Array<{ key: string; label: string }>;
  mapping: Record<string, string>;
  summary: Record<string, unknown>;
  row_errors: Array<{ row_no: number; code: string }>;
  row_version: number;
}

export interface LearningHistoryData {
  years: Array<{
    university_year: number;
    academic_year: string;
    terms: Array<{
      term_id: string; code: string; name: string;
      courses: Array<{
        course_id: string; course_code: string; course_title: string; class_type: "TEACHING";
        enrollment: { public_id: string; cycle_no: number; status: string; activated_at: Iso8601 | null; ended_at: Iso8601 | null };
        experiments: Array<{ task_id: string; publication_id: string; title: string; status: string; progress: number; completed_at: Iso8601 | null; decision: string | null; score: string | null }>;
      }>;
    }>;
  }>;
}

export interface NotificationPreferences {
  portal: Portal;
  channels: Record<string, boolean>;
  muted_kinds: string[];
  digest_enabled: boolean;
  row_version: number | null;
}

export interface OIDCIdentity {
  public_id: string;
  provider_id: string;
  account_id: string;
  subject_hint: string;
  status: "ACTIVE" | "UNLINKED" | string;
  last_authenticated_at?: Iso8601 | null;
  row_version: number;
}

export interface OIDCStart {
  authorization_url: string;
  state: string;
}

export type AgentMode = components["schemas"]["AgentModeEnum"];
export type ToolRequest = components["schemas"]["ToolWrite"];
export type ToolDecision = components["schemas"]["ToolDecision"];
export type AgentFeedback = components["schemas"]["FeedbackWrite"];
export type VerificationUpdate = components["schemas"]["IdentityVerificationUpdate"];
export type NotificationPreferenceUpdate = components["schemas"]["PatchedPreference"];
export type EnrollmentExitCheck = components["schemas"]["CheckData"];
export type DownloadGrant = components["schemas"]["DownloadGrantData"];
export type DownloadGrantRevoke = components["schemas"]["DownloadGrantRevokeData"];
export type ReportAttachmentData = components["schemas"]["ReportAttachmentData"];
export type ReportAttachmentUpload = components["schemas"]["ReportAttachmentUploadData"];
export type ReportAttachmentCreate = components["schemas"]["ReportAttachmentCreate"];

export interface AgentProfile {
  course_id: string;
  enrollment_id: string;
  profile: { public_id: string; modes: AgentMode[]; status: string; version_no: number; row_version: number } | null;
  capabilities: { modes: AgentMode[]; tool_risk: string | null } | null;
}
export interface AgentSession {
  public_id: string; course_id: string; enrollment_id: string; task_id: string | null;
  mode: AgentMode; status: string; profile_id: string; profile_version: number; row_version: number;
}
export interface AgentToolCall {
  public_id: string; session_id: string; tool_name: string; risk: string;
  state: { public_id: string; status: string; output: unknown; error_code: string; row_version: number } | null;
}
export interface AgentResearchStatus {
  provider: "BAIDU" | "BING" | "DIRECT_URL";
  url: string;
  status: "FOUND" | "NO_RESULTS" | "NO_RELEVANT_RESULTS" | "READ_FAILED" | "FAILED";
  search_status?: "SUCCEEDED" | "FAILED" | "PARTIAL" | "NOT_ATTEMPTED";
  relevance_status?: "RELEVANT" | "NO_RELEVANT_RESULTS" | "NOT_APPLICABLE" | "UNKNOWN";
  read_status?: "SUCCEEDED" | "FAILED" | "PARTIAL" | "NOT_ATTEMPTED";
  citation_status?: "SUPPORTED" | "UNSUPPORTED" | "UNVERIFIED" | "NOT_CITED";
  error_code?: string;
}

export interface AgentMessage {
  public_id: string; role: string; body: string; status: string; created_at: Iso8601;
  citation_status?: "CITED" | "NO_RELIABLE_SOURCE" | "NOT_APPLICABLE";
  citations: Array<{ public_id: string; title: string; snippet: string; accessible: boolean; asset_id: string | null }>;
  web_sources?: Array<{ title: string; snippet: string; evidence?: string; url: string; reference?: number; relevance_status?: string; citations?: Array<{ reference: number; quote: string; supported: boolean }> }>;
  web_search?: AgentResearchStatus | null;
  research_status?: AgentResearchStatus | null;
  research_diagnostics?: { message_id: string; trace_id: string; steps: Array<{ operation?: string; source_id?: string; query?: string; provider?: string; status?: string; result_urls?: string[]; relevance_status?: string; read_status?: string; error_code?: string; url?: string }> } | null;
  tool_calls: AgentToolCall[];
}
export interface CourseAnswer {
  public_id: string; question_id: string; author_id: string; author_name: string; body: string; status: string; row_version: number;
}
export interface CourseQuestion {
  public_id: string; course_id: string; author_id: string; author_name: string; title: string; body: string;
  status: string; pinned: boolean; row_version: number; answers: CourseAnswer[];
}
export interface LearningRecommendation {
  public_id: string; course_id: string; task_id: string | null; kind: string; title: string;
  explanation: string; valid_until: Iso8601 | null;
}
export interface LearningRiskSignal {
  public_id: string; course_id: string; student_id: string; task_id: string | null;
  kind: string; severity: string; status: string; explanation: string; row_version: number;
}

export interface Chapter {
  content?: string;
  public_id: string;
  course_id: string;
  title: string;
  description?: string | null;
  sort_order: number;
  status: string;
  row_version: string;
}

export interface Material {
  public_id: string;
  title: string;
  type?: string;
  kind?: "FILE" | "LINK" | "TEXT" | string;
  status?: string;
  chapter_id?: string | null;
  current_version_id?: string | null;
  link_url?: string;
  text_content?: string;
  object_asset_id?: string | null;
  version_status?: string | null;
  asset_name?: string;
  size_bytes?: number | null;
  row_version?: string;
}

export interface Announcement {
  public_id: string;
  title: string;
  body?: string;
  published_at?: Iso8601 | null;
  status?: string;
  pinned?: boolean;
  row_version?: string;
}

export interface CalendarEvent {
  public_id: string;
  course_id?: string;
  course_title?: string;
  title: string;
  description?: string;
  start_at: Iso8601;
  end_at?: Iso8601 | null;
  kind?: string;
  ref_id?: string | null;
  ref_status?: string | null;
}

export interface WeeklyStudy {
  minutes_by_day: number[];
  total_minutes: number;
  last_week_minutes: number;
  has_records: boolean;
}

export interface StudentDashboard {
  counts?: Record<string, number>;
  weekly_study?: WeeklyStudy;
  next_tasks?: Array<Record<string, unknown>>;
}

export type TaskStatus =
  | "ASSIGNED" | "PROVISIONING" | "READY" | "IN_PROGRESS" | "REPORT_DRAFT"
  | "SUBMITTED" | "UNDER_REVIEW" | "COMPLETED" | "REJECTED" | "FAILED" | "WITHDRAWN";

export interface Blocker {
  code?: string;
  reason?: string;
  detail?: string;
}

export interface Task {
  parts?: import("./assessment").AssessmentPart[];
  course_chapter_id?: string | null;
  assessment_available?: boolean;
  workspace_available?: boolean;
  public_id: string;
  course_id: string;
  publication_id: string;
  enrollment_id?: string;
  student_id?: string;
  student_name?: string;
  score?: string | null;
  max_score?: string;
  grades_published_at?: Iso8601 | null;
  retake_of_task_id?: string | null;
  has_retake?: boolean;
  retake_task_id?: string | null;
  title: string;
  template_name?: string;
  template_version_id?: string;
  runtime_type?: string;
  report_required?: boolean;
  status: TaskStatus;
  submitted_at?: Iso8601 | null;
  terminal_target?: string | null;
  progress: number;
  window_start?: Iso8601 | null;
  window_end?: Iso8601 | null;
  effective_deadline?: Iso8601 | null;
  allowed_actions: string[];
  allowed_operations?: string[];
  blockers: Blocker[];
  current_failure?: { code?: string; message?: string } | null;
  provisioning?: Record<string, unknown> | null;
  row_version: string;
}

export interface ReportAttachment {
  asset_id: string;
  file_name: string;
  size_bytes?: number;
  scan_status: string;
  status?: string;
  uploaded_at?: Iso8601;
}

export interface TeachingCourseList {
  courses: Array<Course & { student_count?: number; template_count?: number; pending_enrollments?: number }>;
}

export interface Template {
  public_id: string;
  course_id: string;
  name: string;
  category?: string;
  description?: string | null;
  status: string;
  current_version_no?: number;
  current_version_id?: string | null;
  row_version: string;
}

export interface TemplateVersion {
  public_id: string;
  template_id: string;
  version_no: number;
  status: string;
  runtime_type?: string;
  runtime_adapter_id?: string | null;
  image_id?: string | null;
  image_digest?: string | null;
  resource_profile_id?: string | null;
  report_template?: string | null;
  report_template_asset_id?: string | null;
  environment_snapshot?: { environment_id?: string; name?: string; language?: "python" | "c" | "cpp" | "java" | "go"; memory_mb?: number };
  report_policy?: Record<string, unknown>;
  review_policy?: Record<string, unknown>;
  spec_digest?: string;
  retention_days?: number;
  row_version: string;
  chapters?: TemplateChapter[];
}

export interface TemplateChapter {
  public_id: string;
  title: string;
  description?: string | null;
  learning_objectives?: string[];
  sort_order: number;
  status: string;
  tasks: TemplateTask[];
}

export interface TemplateTask {
  public_id: string;
  title: string;
  description?: string | null;
  instructions?: string[];
  task_type: string;
  sort_order: number;
  status: string;
  submission_policy?: string;
  grading_policy?: string;
}

export interface PrecheckRun {
  public_id: string;
  template_version_id: string;
  status: "QUEUED" | "RUNNING" | "RETRY" | "PASSED" | "FAILED";
  stage_results?: Array<{ stage: string; result: string; at?: Iso8601 }>;
  error_code?: string;
  error_detail?: Record<string, unknown>;
  created_at?: Iso8601;
  finished_at?: Iso8601 | null;
  trace_id?: string;
}

export interface Publication {
  report_required?: boolean;
  direct_assessment?: boolean;
  grades_published_at?: Iso8601 | null;
  report_template?: { asset_id: string; file_name: string } | null;
  course_chapter_id?: string | null;
  public_id: string;
  course_id: string;
  retake_of_publication_id?: string | null;
  template_version_id: string;
  template_name?: string;
  version_no?: number;
  title: string;
  description?: string | null;
  status: "DRAFT" | "PRECHECK" | "READY" | "PUBLISHING" | "PUBLISHED" | "WITHDRAWN" | "CLOSED" | "FAILED";
  audience_mode?: string;
  window_start?: Iso8601 | null;
  window_end?: Iso8601 | null;
  assignment_deadline?: Iso8601 | null;
  audience_count?: number;
  publication_error?: { code?: string; message?: string; trace_id?: string } | null;
  allowed_actions?: string[];
  blockers?: Blocker[];
  row_version: string;
}

export interface Invitation {
  recoverable?: boolean;
  public_id: string;
  course_id: string;
  code: string;
  status: string;
  usage_limit?: number | null;
  used_count?: number;
  expires_at?: Iso8601 | null;
}

export interface ImportJob {
  public_id?: string;
  summary?: { total?: number; valid?: number; create?: number; existing?: number; errors?: number; succeeded?: number; created?: number; failed?: number };
  items?: Array<{ row_no: number; error_code?: string; status: string; student_name?: string; student_number?: string;
    activation_code?: string | null; activation_expires_at?: string; activation_can_renew?: boolean }>;
  job_id: string;
  status: "PENDING" | "PRECHECKING" | "READY" | "SUBMITTED" | "PRECHECK_FAILED" | "RUNNING" | "COMPLETED" | "FAILED";
  stages?: Array<{ name: string; status: string }>;
  stats?: Record<string, number>;
  row_version?: string;
}

export interface Rubric {
  public_id: string;
  course_id: string;
  name: string;
  description?: string | null;
  status: string;
  current_version_id?: string | null;
  row_version?: string;
}

/** 平台端契约对象 */

export interface PlatformUser {
  student_number?: string | null;
  public_id: string;
  username: string;
  display_name: string;
  email: string;
  account_status: string;
  teacher_qualification?: { status?: string } | null;
  admin_assignment?: { role?: string } | null;
  row_version?: string;
}

export interface Verification {
  public_id: string;
  target_user_name?: string;
  kind: string;
  status: string;
  submitted_at?: Iso8601;
  reviewer_note?: string | null;
  payload_summary?: Record<string, unknown>;
}

export interface PlatformImage {
  public_id: string;
  display_tag: string;
  registry?: string;
  repository?: string;
  digest?: string;
  scan_status: string;
  approval_status: string;
  risk_level?: string;
  scanned_at?: Iso8601 | null;
  approved_at?: Iso8601 | null;
  row_version: string;
}

export interface ImageCreateInput {
  registry: string;
  repository: string;
  display_tag?: string;
  digest?: string;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  reason: string;
}

export interface ImageScanReportInput {
  scan_status: "CLEAN" | "INFECTED" | "FAILED";
  scan_report_ref?: string;
  risk_level: "LOW" | "MEDIUM" | "HIGH";
  reason: string;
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
  cpu_limit_millicores?: number;
  memory_limit_mb?: number;
  row_version: string;
}

export interface RuntimeAdapter {
  public_id: string;
  code: string;
  name: string;
  runtime_type: string;
  driver: string;
  status: string;
  health_status: string;
  node_count?: number;
  capacity_cpu_millicores?: number;
  available_cpu_millicores?: number;
  capacity_memory_mb?: number;
  available_memory_mb?: number;
  last_health_at?: Iso8601 | null;
  row_version: string;
}

export interface Quota {
  public_id: string;
  scope?: string;
  metric: string;
  limit_value: number;
  used_value?: number;
  status?: string;
  row_version?: string;
}

export interface Compensation {
  public_id: string;
  task_type: string;
  subject_type: string;
  subject_ref: string;
  status: string;
  attempt_count: number;
  max_attempts: number;
  next_attempt_at?: string | null;
  error_code?: string | null;
  trace_id?: string;
  row_version: string;
}

export interface Instance {
  public_id: string;
  task_id?: string | null;
  template_name?: string;
  student_name?: string;
  resource_profile_name?: string;
  status: string;
  health_status?: string;
  started_at?: Iso8601 | null;
  orphaned?: boolean;
  last_activity_at?: Iso8601 | null;
}

export interface Anomaly {
  public_id: string;
  kind: "task" | "report-scan" | "precheck" | "instance";
  target_ref: string;
  level: "INFO" | "HIGH" | "MEDIUM" | "LOW";
  status: string;
  code?: string;
  message: string;
  trace_id?: string;
  occurred_at?: Iso8601;
  assignee?: string | null;
  payload?: Record<string, unknown>;
}

export interface OperationLog {
  id: string;
  occurred_at: Iso8601;
  actor_name?: string;
  actor?: string;
  action: string;
  target: string;
  result: string;
  trace_id?: string;
  detail?: Record<string, unknown>;
}

export interface OperationsOverview {
  counts?: Record<string, number>;
  health?: Array<{ name: string; status: string; detail?: string }>;
  logs_head?: OperationLog[];
}

export interface ModelRoute {
  public_id: string;
  name?: string;
  scope?: string;
  model: string;
  status?: string;
  row_version?: string;
}

export interface ToolPolicy {
  public_id: string;
  name: string;
  scope?: string;
  tools: Array<{ key: string; mode: "ALLOW" | "DENY" | "ASK" }>;
  row_version?: string;
}

export interface UsageCost {
  scope?: string;
  course?: string;
  tokens_in?: number;
  tokens_out?: number;
  cost_minor?: number;
  currency_code?: string;
  window?: string;
}

export interface NotificationItem {
  public_id?: string;
  row_version?: number;
  read_at?: Iso8601 | null;
  id: string;
  kind?: string;
  title: string;
  body?: string;
  read: boolean;
  created_at?: Iso8601;
  links?: Array<{ label?: string; task_id?: string; course_id?: string; url?: string }>;
}

/** 任务操作常量 */
export const TASK_ACTION = {
  START: "start",
  ENTER: "enter",
  RETRY: "retry",
  COMPLETE: "complete",
  EXTENSION: "extension",
  SUBMIT_REPORT: "submit_report",
  VIEW_WORKBENCH: "view_workbench",
} as const;

export const PUBLICATION_ACTION = {
  PUBLISH: "publish",
  WITHDRAW: "withdraw",
  CLOSE: "close",
  PRECHECK: "precheck",
} as const;

export interface GradeSummary {
  expected: number;
  completed: number;
  completion_rate: number | null;
  score: number;
  max_score: number;
  percent: number | null;
}

export interface ReleasedGradeReport {
  summary: GradeSummary & { failure_rate: number | null };
  experiments: Array<GradeSummary & { publication_id: string; title: string; deadline: Iso8601; released_at: Iso8601 }>;
  students: Array<GradeSummary & { student_id: string; student_name: string; rank: number | null; failed: boolean | null }>;
  parts: Array<{ kind: string; label: string; percent: number | null; suggestion: string }>;
  results: Array<{ publication_id: string; task_id: string | null; student_id: string; student_name: string;
    score: number; max_score: number; status: "NOT_SUBMITTED" | "PARTIAL" | "SUBMITTED" }>;
  awaiting_confirmation: Array<{ task_id: string; reason: string }>;
}
