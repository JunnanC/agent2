import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
// Vitest must bypass a generated sibling index.js in this checkout; production imports use the package entrypoint.
// @ts-expect-error Vitest resolves the TypeScript source directly.
import { agentApi, meApi, oidcApi, platformApi, studentApi, teachingApi, teachingAgentApi, timetableApi } from "./index.ts";

const envelope = (data: unknown) => ({ data, meta: { trace_id: "trace-1" } });

describe("student API contracts", () => {
  beforeEach(() => {
    document.cookie = "csrftoken=student-contract; Path=/";
    vi.stubGlobal("fetch", vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = String(input);
      if (url.endsWith("/auth/csrf")) {
        return new Response(JSON.stringify(envelope({ csrf: "ok" })), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/auth/oidc/campus/start")) {
        return new Response(JSON.stringify(envelope({ authorization_url: "https://issuer/authorize", state: "s" })), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/auth/oidc/campus/callback")) {
        return new Response(JSON.stringify(envelope({ public_id: "identity-1" })), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/notifications/notice-1/read")) {
        return new Response(JSON.stringify(envelope({ public_id: "notice-1", row_version: 2 })), { status: 200, headers: { "Content-Type": "application/json" } });
      }
      if (url.includes("/me/timetable-imports") && init?.method === "POST") {
        return new Response(JSON.stringify(envelope({ public_id: "job-1", status: "MAPPING_REQUIRED", row_errors: [] })), { status: 201, headers: { "Content-Type": "application/json" } });
      }
      return new Response(JSON.stringify(envelope([])), { status: 200, headers: { "Content-Type": "application/json" } });
    }));
  });

  afterEach(() => { document.cookie = "csrftoken=; Max-Age=0; Path=/"; vi.unstubAllGlobals(); });

  it("requests the selected grade workbook and preserves its base64 payload", async () => {
    const workbook = { filename: "grades.xlsx", content_base64: "UEsDBAD/" };
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(envelope(workbook)), { status: 200, headers: { "Content-Type": "application/json" } }));
    expect(await teachingApi.exportReleasedGrades("course-1", ["P1", "P2"])).toEqual(workbook);
    const url = new URL(String(vi.mocked(fetch).mock.calls[0]?.[0]), "https://teacher.localhost");
    expect(url.pathname).toBe("/api/v2/teaching/courses/course-1/analytics/grades/export");
    expect(url.searchParams.get("publication_ids")).toBe("P1,P2");
  });

  it("uses the course calendar resource and maps backend date fields", async () => {
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(envelope([{ starts_at: "2026-11-01T00:00:00Z", ends_at: null, title: "实验" }])), { status: 200, headers: { "Content-Type": "application/json" } }));
    const result = await studentApi.courseCalendarEvents("course-1");
    expect(result.rows[0]).toMatchObject({ start_at: "2026-11-01T00:00:00Z", end_at: null });
    expect(String(vi.mocked(fetch).mock.calls[0]?.[0])).toContain("/courses/course-1/calendar");
  });

  it("sends notification version and idempotency headers", async () => {
    await meApi.markNotificationRead("notice-1", 1, "read-once");
    const init = vi.mocked(fetch).mock.calls.at(-1)?.[1] as RequestInit;
    const headers = new Headers(init.headers);
    expect(headers.get("If-Match")).toBe('"1"');
    expect(headers.get("Idempotency-Key")).toBe("read-once");
  });

  it("keeps the uploaded workbook as multipart FormData", async () => {
    const workbook = new File(["xlsx-bytes"], "schedule.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
    await timetableApi.upload(workbook, "term-1");
    const init = vi.mocked(fetch).mock.calls.at(-1)?.[1] as RequestInit;
    expect(init.body).toBeInstanceOf(FormData);
    expect((init.body as FormData).get("file")).toBe(workbook);
    expect((init.body as FormData).get("term_id")).toBe("term-1");
    expect(new Headers(init.headers).get("Content-Type")).toBeNull();
    expect(new Headers(init.headers).get("Idempotency-Key")).toBeTruthy();
  });

  it("uploads student files with the batch password and a stable idempotency key", async () => {
    const file = new File(["学号,姓名\n001234,张三"], "students.csv");
    await platformApi.importStudentFile(file, "Secret-2026!abc", "batch-once");
    const [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/platform/student-imports");
    expect(init?.body).toBeInstanceOf(FormData);
    expect((init?.body as FormData).get("file")).toBe(file);
    expect((init?.body as FormData).get("initial_password")).toBe("Secret-2026!abc");
    expect(new Headers(init?.headers).get("Content-Type")).toBeNull();
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("batch-once");
  });

  it("previews student columns and submits the administrator mapping with activation enabled", async () => {
    const file = new File(["xlsx"], "students.xlsx");
    await platformApi.previewStudentFile(file, 1, 3);
    let [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/platform/student-imports/preview");
    expect((init?.body as FormData).get("sheet_index")).toBe("1");
    expect((init?.body as FormData).get("header_row")).toBe("3");
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBeTruthy();
    expect(new Headers(init?.headers).get("Content-Type")).toBeNull();
    const column_mapping = { student_number: 1, display_name: 2, class_name: 3 };
    await platformApi.importStudentFile(file, { sheet_index: 1, header_row: 3, column_mapping }, "mapped-once");
    [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/platform/student-imports");
    expect(JSON.parse(String((init?.body as FormData).get("column_mapping")))).toEqual(column_mapping);
    expect((init?.body as FormData).get("activation_required")).toBe("true");
    expect((init?.body as FormData).has("initial_password")).toBe(false);
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("mapped-once");
  });

  it("supports OIDC start and callback wrappers", async () => {
    const start = await oidcApi.start("campus");
    expect(start.authorization_url).toContain("/authorize");
    await oidcApi.callback("campus", { state: "s", nonce: "n", iss: "https://issuer", subject: "sub" });
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("subject=sub");
  });

  it("removes a student through the teaching removal command with version and idempotency headers", async () => {
    const removed = { public_id: "enrollment-1", status: "REMOVED", row_version: 10 };
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(envelope(removed)), {
      status: 200, headers: { "Content-Type": "application/json" },
    }));
    const result = await teachingApi.removeEnrollment("course-1", "enrollment-1", { reason: "教师移除学生" }, "9", "remove-once");
    const [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/teaching/courses/course-1/enrollments/enrollment-1/remove");
    expect(init?.method).toBe("POST");
    expect(JSON.parse(String(init?.body))).toEqual({ reason: "教师移除学生" });
    expect(new Headers(init?.headers).get("If-Match")).toBe('"9"');
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("remove-once");
    expect(result).toEqual(removed);
  });

  it("sends enrollment commands with latest version and distinct command bodies", async () => {
    await studentApi.dropCheck("enrollment-1");
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/me/enrollments/enrollment-1/drop-check");
    await studentApi.dropEnrollment("enrollment-1", { reason: "选课调整" }, 9, "drop-once");
    const [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/me/enrollments/enrollment-1/drop");
    expect(JSON.parse(String(init?.body))).toEqual({ reason: "选课调整" });
    expect(new Headers(init?.headers).get("If-Match")).toBe('"9"');
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("drop-once");
    await studentApi.withdrawEnrollment("enrollment-1", 3, "withdraw-once");
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/withdraw");
    expect(new Headers(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.headers).get("If-Match")).toBe('"3"');
  });

  it("uploads mappings with PUT and confirms through the separate POST route", async () => {
    await timetableApi.updateMapping("job-1", { course_title: "课程名" });
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/teaching/timetable-imports/job-1/mapping");
    expect(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.method).toBe("PUT");
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ mapping: { course_title: "课程名" } });
    await timetableApi.confirm("job-1");
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/teaching/timetable-imports/job-1/confirm");
    expect(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.method).toBe("POST");
  });

  it("keeps course assistant commands scoped, versioned and idempotent", async () => {
    await teachingAgentApi.create("course-1", { modes: ["CODE_ASSIST"], model_route: "route-1" }, "create-once");
    let [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/teaching/courses/course-1/agent-profiles");
    expect(JSON.parse(String(init?.body))).toEqual({ modes: ["CODE_ASSIST"], model_route: "route-1" });
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("create-once");
    const profile = { public_id: "profile-1", course_id: "course-1", version_no: 1, row_version: 7,
      status: "EVALUATING" as const, modes: [], model_route: "route-1", last_eval_run_id: null };
    await teachingAgentApi.evaluate("course-1", profile, "check-once");
    [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
    expect(String(url)).toContain("/agent-profiles/profile-1/evaluate");
    expect(new Headers(init?.headers).get("If-Match")).toBe('"7"');
    expect(new Headers(init?.headers).get("Idempotency-Key")).toBe("check-once");
    for (const action of ["activate", "retire"] as const) {
      await teachingAgentApi.action("course-1", profile, action, `${action}-once`);
      [url, init] = vi.mocked(fetch).mock.calls.at(-1)!;
      expect(String(url)).toContain(`/teaching/courses/course-1/agent-profiles/profile-1/${action}`);
      expect(init?.method).toBe("POST");
      expect(JSON.parse(String(init?.body))).toEqual({});
      expect(new Headers(init?.headers).get("If-Match")).toBe('"7"');
      expect(new Headers(init?.headers).get("Idempotency-Key")).toBe(`${action}-once`);
    }
    await teachingAgentApi.evaluation("course-1", "run-1");
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/teaching/courses/course-1/agent-eval-runs/run-1");
  });

  it("uses course/task Agent scope and preserves asynchronous message acknowledgements", async () => {
    await agentApi.createTaskSession("task-1", "REPORT_COACH", "session-once");
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/tasks/task-1/agent-sessions");
    expect(JSON.parse(String(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.body))).toEqual({ mode: "REPORT_COACH" });
    await agentApi.createCourseSession("course-1", "KNOWLEDGE_QA", "course-session");
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/courses/course-1/agent-sessions");
    const acknowledged = { public_id: "message-1", role: "USER", status: "COMPLETE", body: "问题" };
    vi.mocked(fetch).mockResolvedValueOnce(new Response(JSON.stringify(envelope(acknowledged)), { status: 202 }));
    expect(await agentApi.sendMessage("session-1", "问题", "message-once")).toEqual(acknowledged);
    expect(new Headers(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.headers).get("Idempotency-Key")).toBe("message-once");
    await agentApi.decideToolCall("tool-1", { decision: "REJECTED" }, 7, "tool-once");
    expect(new Headers(vi.mocked(fetch).mock.calls.at(-1)?.[1]?.headers).get("If-Match")).toBe('"7"');
    expect(String(vi.mocked(fetch).mock.calls.at(-1)?.[0])).toContain("/agent-tool-calls/tool-1/decide");
  });


});
