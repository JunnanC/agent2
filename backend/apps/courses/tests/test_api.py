from datetime import UTC, datetime, timedelta
from unittest.mock import patch

import yaml
from django.http import HttpResponse
from django.test import Client, TestCase
from django.utils import timezone

from apps.accounts.tests.helpers import create_user, grant_admin, grant_teacher

from ..content_services import create_invitation
from ..models import AcademicTerm, Course, CourseSchedule, Enrollment, Invitation
from ..services import ActorContext, current_academic_term

PROXY_HEADERS = {
    "HTTP_X_PROXY_CONTEXT": "ingress-v1",
    "REMOTE_ADDR": "127.0.0.1",
}


class CourseApiTests(TestCase):
    password = "ValidPassword!234"

    def test_delete_schedule_syncs_both_timetables_and_preserves_course_members(self) -> None:
        from apps.core.models import AuditLog

        from .helpers import create_draft_course

        course = create_draft_course(self.teacher)
        slot = CourseSchedule.objects.create(
            course=course, weekday=1, start_period=1, end_period=2, week_start=1, week_end=16,
        )
        remaining = CourseSchedule.objects.create(
            course=course, weekday=1, start_period=1, end_period=2, week_start=1, week_end=16,
            week_parity="ODD", classroom="教2-301",
        )
        enrollment = Enrollment.objects.create(
            course=course, student=self.student, cycle_no=1, status="ACTIVE",
            applied_at=timezone.now(),
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {"HTTP_X_CSRFTOKEN": csrf, "HTTP_X_PORTAL": "TEACHING", **PROXY_HEADERS}
        base = f"/api/v2/teaching/courses/{course.public_id}/timetable"
        response = client.delete(
            f"{base}/{slot.public_id}", HTTP_IF_MATCH=f'"{slot.row_version}"', **headers,
        )
        assert response.status_code == 204, response.content
        slot.refresh_from_db()
        assert slot.deleted_at is not None and slot.deletion_key == slot.public_id
        assert slot.row_version == 2
        assert Course.objects.filter(pk=course.pk, deleted_at__isnull=True).exists()
        assert Enrollment.objects.filter(pk=enrollment.pk, status="ACTIVE").exists()
        assert AuditLog.objects.filter(
            action="course.schedule.delete", target_ref=slot.public_id,
        ).exists()
        for path in (base, "/api/v2/teaching/timetable"):
            response = client.get(path, {"term_id": course.term.public_id}, **headers)
            assert response.status_code == 200, response.content
            assert [item["public_id"] for item in response.json()["data"]["schedules"]] == [
                remaining.public_id,
            ]
        student = Client()
        self._login(student, portal="USER", identifier=self.student.email)
        response = student.get(
            "/api/v2/me/timetable", {"term_id": course.term.public_id},
            HTTP_X_PORTAL="USER", **PROXY_HEADERS,
        )
        assert [item["public_id"] for item in response.json()["data"]["schedules"]] == [
            remaining.public_id,
        ]
        assert client.delete(
            f"{base}/{remaining.public_id}", HTTP_IF_MATCH=f'"{remaining.row_version}"', **headers,
        ).status_code == 204
        assert client.get(base, **headers).json()["data"]["schedules"] == []
        # Deleting does not reserve the slot forever, even across repeated add/delete cycles.
        for index in range(2):
            response = client.post(
                base, {"schedules": [{"weekday": 1, "start_period": 1, "end_period": 2,
                                      "week_start": 1, "week_end": 16}]},
                content_type="application/json", HTTP_IDEMPOTENCY_KEY=f"re-add-slot-{index}",
                **headers,
            )
            assert response.status_code == 201, response.content
            created = response.json()["data"][0]
            assert client.delete(
                f'{base}/{created["public_id"]}',
                HTTP_IF_MATCH=f'"{created["row_version"]}"', **headers,
            ).status_code == 204
        assert client.delete(
            f"{base}/{slot.public_id}", HTTP_IF_MATCH='"2"', **headers,
        ).status_code == 404
        assert client.put(
            f"{base}/{slot.public_id}", {"week_start": 1, "week_end": 10, "week_parity": "ALL"},
            content_type="application/json", HTTP_IF_MATCH='"2"', **headers,
        ).status_code == 404

    def test_delete_schedule_rejects_missing_stale_versions_and_wrong_course(self) -> None:
        from .helpers import create_draft_course, create_teacher

        course = create_draft_course(self.teacher)
        slot = CourseSchedule.objects.create(course=course, weekday=1, start_period=1, end_period=2)
        other = create_draft_course(create_teacher(suffix="delete-other"), code="DELETE-OTHER")
        other_slot = CourseSchedule.objects.create(
            course=other, weekday=1, start_period=1, end_period=2,
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {"HTTP_X_CSRFTOKEN": csrf, "HTTP_X_PORTAL": "TEACHING", **PROXY_HEADERS}
        base = f"/api/v2/teaching/courses/{course.public_id}/timetable"
        path = f"{base}/{slot.public_id}"
        assert client.delete(path, **headers).status_code == 428
        assert client.delete(path, HTTP_IF_MATCH="invalid", **headers).status_code == 400
        assert client.delete(path, HTTP_IF_MATCH='"999"', **headers).status_code == 412
        assert client.delete(
            f"{base}/{other_slot.public_id}", HTTP_IF_MATCH='"1"', **headers,
        ).status_code == 404
        assert client.delete(
            f"/api/v2/teaching/courses/{other.public_id}/timetable/{other_slot.public_id}",
            HTTP_IF_MATCH='"1"', **headers,
        ).status_code == 403
        for status in ("CLOSED", "ARCHIVED"):
            Course.objects.filter(pk=course.pk).update(status=status)
            assert client.delete(path, HTTP_IF_MATCH='"1"', **headers).status_code == 409
        slot.refresh_from_db()
        assert slot.row_version == 1
        assert CourseSchedule.objects.filter(pk=other_slot.pk).exists()

    def test_add_schedules_replays_syncs_students_and_rolls_back_duplicate_batch(self) -> None:
        from .helpers import create_draft_course, create_teacher

        course = create_draft_course(self.teacher)
        Enrollment.objects.create(
            course=course, student=self.student, cycle_no=1, status="ACTIVE",
            applied_at=timezone.now(),
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {"HTTP_X_CSRFTOKEN": csrf, "HTTP_X_PORTAL": "TEACHING", **PROXY_HEADERS}
        path = f"/api/v2/teaching/courses/{course.public_id}/timetable"
        slots = [
            {"weekday": day, "start_period": 1, "end_period": 2,
             "week_start": 1, "week_end": 16, "classroom": "A101"}
            for day in (1, 3)
        ]
        assert client.post(
            path, {"schedules": slots}, content_type="application/json", **headers,
        ).status_code == 428
        for _ in range(2):
            response = client.post(
                path, {"schedules": slots}, content_type="application/json",
                HTTP_IDEMPOTENCY_KEY="add-two-slots", **headers,
            )
            assert response.status_code == 201, response.content
        assert response["X-Idempotent-Replayed"] == "true"
        assert CourseSchedule.objects.filter(course=course).count() == 2
        student = Client(enforce_csrf_checks=True)
        self._login(student, portal="USER", identifier=self.student.email)
        response = student.get(
            "/api/v2/me/timetable", {"term_id": course.term.public_id},
            HTTP_X_PORTAL="USER", **PROXY_HEADERS,
        )
        assert response.status_code == 200, response.content
        assert {row["weekday"] for row in response.json()["data"]["schedules"]} == {1, 3}
        response = client.post(
            path, {"schedules": [{**slots[0], "weekday": 5}, slots[0]]},
            content_type="application/json", HTTP_IDEMPOTENCY_KEY="duplicate-slot", **headers,
        )
        assert response.status_code == 409, response.content
        assert CourseSchedule.objects.filter(course=course).count() == 2
        other = create_draft_course(create_teacher(suffix="add-slots-other"), code="ADD-OTHER")
        response = client.post(
            f"/api/v2/teaching/courses/{other.public_id}/timetable", {"schedules": slots},
            content_type="application/json", HTTP_IDEMPOTENCY_KEY="other-slots", **headers,
        )
        assert response.status_code == 403, response.content

    def test_schedule_weeks_update_syncs_timetables_and_checks_versions(self) -> None:
        from .helpers import create_draft_course

        course = create_draft_course(self.teacher)
        slot = CourseSchedule.objects.create(
            course=course, weekday=1, start_period=1, end_period=2, week_start=1, week_end=16,
        )
        untouched = CourseSchedule.objects.create(
            course=course, weekday=3, start_period=3, end_period=4, week_start=1, week_end=16,
        )
        Enrollment.objects.create(
            course=course, student=self.student, cycle_no=1, status="ACTIVE",
            applied_at=timezone.now(),
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {"HTTP_X_CSRFTOKEN": csrf, "HTTP_X_PORTAL": "TEACHING", **PROXY_HEADERS}
        path = f"/api/v2/teaching/courses/{course.public_id}/timetable"
        data = client.get(path, **headers).json()["data"]
        assert data["can_edit"] is True
        assert data["schedules"][0]["public_id"] == slot.public_id
        payload = {
            "week_start": 2, "week_end": 14, "week_parity": "EVEN", "classroom": "实验楼-205",
        }
        assert client.put(
            f"{path}/{slot.public_id}", payload, content_type="application/json", **headers,
        ).status_code == 428
        response = client.put(
            f"{path}/{slot.public_id}", payload, content_type="application/json",
            HTTP_IF_MATCH=f'"{slot.row_version}"', **headers,
        )
        assert response.status_code == 200, response.content
        assert response.json()["data"]["row_version"] == slot.row_version + 1
        assert client.put(
            f"{path}/{slot.public_id}", payload, content_type="application/json",
            HTTP_IF_MATCH=f'"{slot.row_version}"', **headers,
        ).status_code == 412
        for key, value in payload.items():
            assert client.get(path, **headers).json()["data"]["schedules"][0][key] == value
        untouched.refresh_from_db()
        assert untouched.week_start == 1 and untouched.week_end == 16
        student = Client()
        self._login(student, portal="USER", identifier=self.student.email)
        response = student.get(
            "/api/v2/me/timetable", {"term_id": course.term.public_id},
            HTTP_X_PORTAL="USER", **PROXY_HEADERS,
        )
        assert response.status_code == 200, response.content
        changed = response.json()["data"]["schedules"][0]
        assert all(changed[key] == value for key, value in payload.items())

    def test_schedule_classroom_edit_clear_and_legacy_week_updates(self) -> None:
        from .helpers import create_draft_course

        course = create_draft_course(self.teacher)
        slot = CourseSchedule.objects.create(
            course=course, weekday=1, start_period=1, end_period=2, week_start=1, week_end=16,
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {"HTTP_X_CSRFTOKEN": csrf, "HTTP_X_PORTAL": "TEACHING", **PROXY_HEADERS}
        path = f"/api/v2/teaching/courses/{course.public_id}/timetable/{slot.public_id}"
        weeks = {"week_start": 1, "week_end": 16, "week_parity": "ALL"}
        for classroom, expected in (("  实验楼-205  ", "实验楼-205"), ("教1-303", "教1-303")):
            response = client.put(
                path, {**weeks, "classroom": classroom}, content_type="application/json",
                HTTP_IF_MATCH=f'"{slot.row_version}"', **headers,
            )
            assert response.status_code == 200, response.content
            slot.refresh_from_db()
            assert slot.classroom == expected
            assert response.json()["data"]["classroom"] == expected
        response = client.put(
            path, {**weeks, "week_end": 15}, content_type="application/json",
            HTTP_IF_MATCH=f'"{slot.row_version}"', **headers,
        )
        assert response.status_code == 200, response.content
        slot.refresh_from_db()
        assert slot.classroom == "教1-303" and slot.week_end == 15
        version = slot.row_version
        for classroom in ("室" * 129, None):
            response = client.put(
                path, {**weeks, "classroom": classroom}, content_type="application/json",
                HTTP_IF_MATCH=f'"{version}"', **headers,
            )
            assert response.status_code == 400, response.content
        slot.refresh_from_db()
        assert slot.classroom == "教1-303" and slot.row_version == version
        response = client.put(
            path, {**weeks, "classroom": ""}, content_type="application/json",
            HTTP_IF_MATCH=f'"{version}"', **headers,
        )
        assert response.status_code == 200, response.content
        slot.refresh_from_db()
        assert slot.classroom == ""

    def test_schedule_weeks_validation_permissions_and_duplicate_rollback(self) -> None:
        from .helpers import create_draft_course, create_teacher

        course = create_draft_course(self.teacher)
        other = create_draft_course(create_teacher(suffix="schedule-other"), code="OTHER-SLOT")
        slot = CourseSchedule.objects.create(
            course=course, weekday=1, start_period=1, end_period=2, week_start=1, week_end=16,
        )
        CourseSchedule.objects.create(
            course=course, weekday=1, start_period=1, end_period=2,
            week_start=2, week_end=14, week_parity="EVEN",
        )
        other_slot = CourseSchedule.objects.create(
            course=other, weekday=1, start_period=1, end_period=2,
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {"HTTP_X_CSRFTOKEN": csrf, "HTTP_X_PORTAL": "TEACHING",
                   "HTTP_IF_MATCH": f'"{slot.row_version}"', **PROXY_HEADERS}
        base = f"/api/v2/teaching/courses/{course.public_id}/timetable"
        valid = {"week_start": 3, "week_end": 15, "week_parity": "ODD"}
        for invalid in (
            {"week_start": 0}, {"week_end": 61}, {"week_start": 20},
            {"week_parity": "INVALID"}, {"week_start": 4, "week_end": 4},
            {"week_start": 2.5},
        ):
            response = client.put(
                f"{base}/{slot.public_id}", {**valid, **invalid},
                content_type="application/json", **headers,
            )
            assert response.status_code == 400, response.content
        response = client.put(
            f"{base}/{slot.public_id}", {"week_start": 2, "week_end": 14, "week_parity": "EVEN"},
            content_type="application/json", **headers,
        )
        assert response.status_code == 409, response.content
        assert client.put(
            f"{base}/{other_slot.public_id}", valid, content_type="application/json", **headers,
        ).status_code == 404
        assert client.put(
            f"/api/v2/teaching/courses/{other.public_id}/timetable/{other_slot.public_id}", valid,
            content_type="application/json", **headers,
        ).status_code == 403
        Course.objects.filter(pk=course.pk).update(status="CLOSED")
        assert client.put(
            f"{base}/{slot.public_id}", valid, content_type="application/json", **headers,
        ).status_code == 409
        slot.refresh_from_db()
        assert slot.week_start == 1 and slot.week_end == 16 and slot.row_version == 1

    def test_calendar_changes_only_owned_courses_and_student_timetable_follows(self) -> None:
        from .helpers import create_draft_course, create_teacher

        mine = create_draft_course(self.teacher, code="CAL-MINE")
        colleague = create_draft_course(create_teacher(suffix="calendar-other"), code="CAL-OTHER")
        CourseSchedule.objects.create(
            course=mine, weekday=2, start_period=1, end_period=2, week_start=1, week_end=8
        )
        Enrollment.objects.create(
            course=mine,
            student=self.student,
            cycle_no=1,
            status="ACTIVE",
            applied_at=timezone.now(),
        )
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        response = client.put(
            "/api/v2/teaching/timetable/calendar",
            {
                "term_id": mine.term.public_id,
                "academic_year": 2026,
                "semester": "第一学期",
                "starts_on": "2026-09-07",
                "ends_on": "2026-11-01",
            },
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            **PROXY_HEADERS,
        )
        assert response.status_code == 200, response.content
        mine.refresh_from_db()
        colleague.refresh_from_db()
        assert mine.term_id != colleague.term_id
        assert response.json()["data"]["term"]["calendar"]["ends_on"] == "2026-11-01"
        student = Client()
        self._login(student, portal="USER", identifier=self.student.email)
        response = student.get(
            "/api/v2/me/timetable",
            {"term_id": mine.term.public_id},
            HTTP_X_PORTAL="USER",
            **PROXY_HEADERS,
        )
        assert response.status_code == 200
        assert response.json()["data"]["schedules"][0]["ends_on"] == "2026-11-01"

    def test_course_delete_requires_owner_and_version_and_preserves_records(self) -> None:
        from .helpers import create_draft_course

        course = create_draft_course(self.teacher)
        CourseSchedule.objects.create(course=course, weekday=1, start_period=1, end_period=2)
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        path = f"/api/v2/teaching/courses/{course.public_id}"
        response = client.delete(
            path,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            HTTP_IF_MATCH='"999"',
            **PROXY_HEADERS,
        )
        assert response.status_code == 412
        response = client.delete(
            path,
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            HTTP_IF_MATCH=f'"{course.row_version}"',
            **PROXY_HEADERS,
        )
        assert response.status_code == 204, response.content
        course.refresh_from_db()
        assert course.deleted_at and course.status == "ARCHIVED"
        assert course.weekly_schedules.count() == 1
        assert client.get(path, HTTP_X_PORTAL="TEACHING", **PROXY_HEADERS).status_code == 404
        response = client.get(
            "/api/v2/teaching/timetable", HTTP_X_PORTAL="TEACHING", **PROXY_HEADERS
        )
        assert response.json()["data"]["classes"] == []

    def test_create_course_with_calendar_and_multipart_calendar_validation(self) -> None:
        from django.http import QueryDict

        from ..timetable_serializers import TimetableUploadSerializer

        calendar = {
            "academic_year": 2026,
            "semester": "第一学期",
            "starts_on": "2026-09-07",
            "ends_on": "2026-12-27",
        }
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        response = client.post(
            "/api/v2/teaching/courses",
            {
                "title": "学期课程",
                "visibility": "UNLISTED",
                "academic_term": calendar,
                "schedules": [{"weekday": 1, "start_period": 1, "end_period": 2}],
            },
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            HTTP_IDEMPOTENCY_KEY="calendar-course",
            **PROXY_HEADERS,
        )
        assert response.status_code == 201, response.content
        course = Course.objects.get(public_id=response.json()["data"]["public_id"])
        assert course.term.name == "2026-2027 学年第一学期"
        assert timezone.localdate(course.teaching_end).isoformat() == "2026-12-27"
        with patch(
            "apps.courses.timetable_views.timezone.now",
            return_value=datetime(2026, 11, 24, tzinfo=UTC),
        ):
            timetable = client.get(
                "/api/v2/teaching/timetable", HTTP_X_PORTAL="TEACHING", **PROXY_HEADERS
            )
        assert timetable.status_code == 200, timetable.content
        timetable_data = timetable.json()["data"]
        assert timetable_data["term"]["public_id"] == course.term.public_id
        assert [row["course_id"] for row in timetable_data["classes"]] == [course.public_id]
        assert [row["course_id"] for row in timetable_data["schedules"]] == [course.public_id]
        data = QueryDict("", mutable=True)
        for key, value in calendar.items():
            data[f"academic_term.{key}"] = str(value)
        from django.core.files.uploadedfile import SimpleUploadedFile

        data["file"] = SimpleUploadedFile("schedule.xlsx", b"xlsx")
        serializer = TimetableUploadSerializer(data=data)
        assert serializer.is_valid(), serializer.errors
        assert serializer.validated_data["academic_term"]["ends_on"].isoformat() == "2026-12-27"

    def test_course_creation_saves_weekly_schedule(self) -> None:
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        slot = {
            "weekday": 3,
            "start_period": 3,
            "end_period": 4,
            "week_start": 1,
            "week_end": 16,
            "classroom": "教1-302",
        }
        response = client.post(
            "/api/v2/teaching/courses",
            {"title": "排课课程", "visibility": "UNLISTED", "schedules": [slot]},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            HTTP_IDEMPOTENCY_KEY="create-with-schedule",
            **PROXY_HEADERS,
        )
        assert response.status_code == 201, response.content
        schedule = CourseSchedule.objects.get(
            course__public_id=response.json()["data"]["public_id"]
        )
        assert schedule.weekday == 3
        assert schedule.classroom == "教1-302"

    def test_platform_can_read_teaching_class_rosters_without_changing_enrollments(self) -> None:
        from .helpers import create_draft_course

        courses = [create_draft_course(self.teacher, code=f"ROSTER-{index}") for index in (1, 2)]
        for course in courses:
            Course.objects.filter(pk=course.pk).update(status="PUBLISHED")
            Enrollment.objects.create(
                course=course,
                student=self.student,
                cycle_no=1,
                status="ACTIVE",
                applied_at=timezone.now(),
            )
        admin_client = Client()
        self._login(admin_client, portal="PLATFORM", identifier=self.admin.email)
        for course in courses:
            response = admin_client.get(
                f"/api/v2/platform/courses/{course.public_id}/members",
                HTTP_X_PORTAL="PLATFORM",
                **PROXY_HEADERS,
            )
            self.assertEqual(response.status_code, 200, response.content)
            self.assertEqual(response.json()["data"]["class"]["public_id"], course.public_id)
            self.assertEqual(
                [item["student_id"] for item in response.json()["data"]["members"]],
                [self.student.public_id],
            )
        student_client = Client()
        self._login(student_client, portal="USER", identifier=self.student.email)
        response = student_client.get(
            f"/api/v2/platform/courses/{courses[0].public_id}/members",
            HTTP_X_PORTAL="USER",
            **PROXY_HEADERS,
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(
            Enrollment.objects.filter(student=self.student, status="ACTIVE").count(),
            2,
        )

    def _code(self, course_id):
        _, code = create_invitation(
            course_id=course_id,
            actor=self.teacher,
            max_uses=100,
            expires_at=timezone.now() + timedelta(days=1),
            context=ActorContext(self.teacher.public_id, "TEACHING", "a" * 32),
        )
        return code

    def setUp(self) -> None:
        self.teacher = create_user(
            email="teacher@example.edu",
            username="teacher",
            password=self.password,
        )
        grant_teacher(self.teacher)
        self.student = create_user(
            email="student@example.edu",
            username="student",
            password=self.password,
        )
        self.admin = create_user(
            email="admin@example.edu",
            username="admin",
            password=self.password,
        )
        grant_admin(self.admin)
        self.term = current_academic_term()

    def _login(self, client: Client, *, portal: str, identifier: str) -> str:
        client.get(
            "/api/v2/auth/csrf",
            HTTP_X_PORTAL=portal,
            **PROXY_HEADERS,
        )
        token = str(client.cookies["csrftoken"].value)
        with (
            patch("apps.accounts.views.check_login_rate_limit", return_value="rate-key"),
            patch("apps.accounts.views.clear_login_rate_limit"),
        ):
            response = client.post(
                "/api/v2/auth/login",
                {"identifier": identifier, "password": self.password},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=token,
                HTTP_X_PORTAL=portal,
                **PROXY_HEADERS,
            )
        self.assertEqual(response.status_code, 200, response.content)
        return token

    def _create_and_publish(self, client: Client, csrf: str) -> dict[str, object]:
        create = client.post(
            "/api/v2/teaching/courses",
            {
                "code": "COURSE-API-001",
                "title": "API Course",
                "summary": "Summary",
                "visibility": "PUBLIC",
                "enrollment_mode": "OPEN",
                "capacity": 1,
            },
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            HTTP_IDEMPOTENCY_KEY="course-create-api",
            **PROXY_HEADERS,
        )
        self.assertEqual(create.status_code, 201, create.content)
        course = create.json()["data"]
        publish = client.post(
            f"/api/v2/teaching/courses/{course['public_id']}/publish",
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="TEACHING",
            HTTP_IDEMPOTENCY_KEY="course-publish-api",
            HTTP_IF_MATCH=create["ETag"],
            **PROXY_HEADERS,
        )
        self.assertEqual(publish.status_code, 200, publish.content)
        return publish.json()["data"]

    def test_invitation_resolution_returns_published_course_and_rejects_invalid_code(self) -> None:
        teacher_client = Client(enforce_csrf_checks=True)
        csrf = self._login(teacher_client, portal="TEACHING", identifier=self.teacher.email)
        data = self._create_and_publish(teacher_client, csrf)
        course = Course.objects.get(public_id=data["public_id"])
        invitation, code = create_invitation(
            course_id=course.public_id,
            actor=self.teacher,
            max_uses=1,
            expires_at=timezone.now() + timedelta(days=1),
            context=ActorContext(self.teacher.public_id, "TEACHING", "i" * 32),
        )
        student_client = Client(enforce_csrf_checks=True)
        self._login(student_client, portal="USER", identifier=self.student.email)
        endpoint = "/api/v2/courses/invitations/resolve"
        response = student_client.get(
            endpoint, {"code": code}, HTTP_X_PORTAL="USER", **PROXY_HEADERS
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"]["public_id"], course.public_id)
        invitation.refresh_from_db()
        self.assertEqual(invitation.used_count, 0)
        Invitation.objects.filter(pk=invitation.pk).update(used_count=1)
        for value in (code, "invalid-code"):
            response = student_client.get(
                endpoint, {"code": value}, HTTP_X_PORTAL="USER", **PROXY_HEADERS
            )
            self.assertEqual(response.status_code, 400, response.content)

    def test_teacher_course_and_student_enrollment_real_api(self) -> None:
        teacher_client = Client(enforce_csrf_checks=True)
        teacher_csrf = self._login(
            teacher_client,
            portal="TEACHING",
            identifier=self.teacher.email,
        )
        course = self._create_and_publish(teacher_client, teacher_csrf)

        student_client = Client(enforce_csrf_checks=True)
        student_csrf = self._login(
            student_client,
            portal="USER",
            identifier=self.student.email,
        )
        catalog = student_client.get(
            "/api/v2/courses",
            HTTP_X_PORTAL="USER",
            **PROXY_HEADERS,
        )
        self.assertEqual(catalog.status_code, 200)
        self.assertEqual(catalog.json()["data"][0]["public_id"], course["public_id"])
        invitation_code = self._code(course["public_id"])
        apply = student_client.post(
            f"/api/v2/courses/{course['public_id']}/enrollments",
            {"application_message": "join", "invitation_code": invitation_code},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=student_csrf,
            HTTP_X_PORTAL="USER",
            HTTP_IDEMPOTENCY_KEY="enroll-api",
            **PROXY_HEADERS,
        )
        self.assertEqual(apply.status_code, 201, apply.content)
        self.assertEqual(apply.json()["data"]["status"], Enrollment.Status.PENDING)
        replay = student_client.post(
            f"/api/v2/courses/{course['public_id']}/enrollments",
            {"application_message": "join", "invitation_code": invitation_code},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=student_csrf,
            HTTP_X_PORTAL="USER",
            HTTP_IDEMPOTENCY_KEY="enroll-api",
            **PROXY_HEADERS,
        )
        self.assertEqual(replay.status_code, 201)
        self.assertEqual(replay["X-Idempotent-Replayed"], "true")
        self.assertEqual(Enrollment.objects.count(), 1)

    def test_teacher_cannot_list_or_manage_another_teachers_course(self) -> None:
        from apps.courses.tests.helpers import create_draft_course, create_teacher

        own = create_draft_course(self.teacher, code="OWN-TEACHING-CLASS")
        other = create_draft_course(create_teacher(suffix="other-owner"), code="OTHER-CLASS")
        client = Client(enforce_csrf_checks=True)
        csrf = self._login(client, portal="TEACHING", identifier=self.teacher.email)
        headers = {**PROXY_HEADERS, "HTTP_X_PORTAL": "TEACHING"}
        endpoint = "/api/v2/teaching/courses"
        response = client.get(endpoint, **headers)
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual([row["public_id"] for row in response.json()["data"]], [own.public_id])
        self.assertEqual(client.get(f"{endpoint}/{own.public_id}", **headers).status_code, 200)
        foreign = f"{endpoint}/{other.public_id}"
        for suffix in ("", "/chapters", "/experiments", "/enrollments"):
            with self.subTest(suffix=suffix):
                response = client.get(f"{foreign}{suffix}", **headers)
                self.assertEqual(response.status_code, 404, response.content)
        response = client.patch(
            foreign,
            {"title": "Unauthorized change"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_IF_MATCH=f'"{other.row_version}"',
            **headers,
        )
        self.assertIn(response.status_code, (403, 404), response.content)
        other.refresh_from_db()
        self.assertNotEqual(other.title, "Unauthorized change")

    def test_term_timetables_and_platform_drill_down(self) -> None:
        from apps.courses.tests.helpers import create_draft_course, create_teacher

        other = create_teacher(suffix="another-timetable-teacher")
        current = create_draft_course(self.teacher, code="DS-01")
        unrelated = create_draft_course(other, code="DS-02")
        past = create_draft_course(self.teacher, code="OLD-DS-01")
        now = timezone.now()
        old_term = AcademicTerm.objects.create(
            code="FIXTURE-OLD",
            name="往期学期",
            starts_at=datetime(2026, 3, 3, 16, tzinfo=UTC),
            ends_at=datetime(2026, 6, 18, 15, tzinfo=UTC),
            status=AcademicTerm.Status.CLOSED,
        )
        Course.objects.filter(pk=past.pk).update(term=old_term, status=Course.Status.ARCHIVED)
        for course in (current, unrelated, past):
            CourseSchedule.objects.create(course=course, weekday=1, start_period=1, end_period=2)
        Enrollment.objects.create(
            course=current,
            student=self.student,
            cycle_no=1,
            status=Enrollment.Status.PENDING,
            applied_at=now,
        )
        Enrollment.objects.create(
            course=past,
            student=self.student,
            cycle_no=1,
            status=Enrollment.Status.ACTIVE,
            applied_at=now,
            activated_at=now,
        )
        clients = {}
        for role, actor in (
            ("TEACHING", self.teacher),
            ("USER", self.student),
            ("PLATFORM", self.admin),
        ):
            clients[role] = Client()
            self._login(clients[role], portal=role, identifier=actor.email)

        def get(role, path, params=None):
            return clients[role].get(
                f"/api/v2/{path}", params or {}, HTTP_X_PORTAL=role, **PROXY_HEADERS
            )

        def ids(response):
            self.assertEqual(response.status_code, 200, response.content)
            return [row["course_id"] for row in response.json()["data"]["classes"]]

        default_schedule = get("TEACHING", "teaching/timetable")
        self.assertEqual(ids(default_schedule), [current.public_id])
        self.assertIsNone(default_schedule.json()["data"]["term"]["calendar"])
        past_schedule = get("TEACHING", "teaching/timetable", {"term_id": old_term.public_id})
        self.assertEqual(ids(past_schedule), [past.public_id])
        expected = {"starts_on": "2026-03-04", "ends_on": "2026-06-18"}
        self.assertEqual(past_schedule.json()["data"]["term"]["calendar"], expected)
        class_schedule = get("TEACHING", f"teaching/courses/{past.public_id}/timetable")
        self.assertEqual(class_schedule.status_code, 200, class_schedule.content)
        self.assertEqual(class_schedule.json()["data"]["term"]["calendar"], expected)
        self.assertEqual(ids(get("USER", "me/timetable")), [])
        self.assertEqual(
            ids(get("USER", "me/timetable", {"term_id": old_term.public_id})), [past.public_id]
        )
        self.assertEqual(get("USER", "me/timetable-imports").status_code, 404)
        endpoint = "platform/term-classes"
        self.assertEqual(get("USER", endpoint).status_code, 403)
        self.assertEqual(get("TEACHING", endpoint).status_code, 403)
        self.assertEqual(
            ids(
                get("PLATFORM", endpoint, {"role": "TEACHER", "person_id": self.teacher.public_id})
            ),
            [current.public_id],
        )
        self.assertEqual(
            ids(
                get(
                    "PLATFORM",
                    endpoint,
                    {
                        "role": "STUDENT",
                        "person_id": self.student.public_id,
                        "term_id": old_term.public_id,
                    },
                )
            ),
            [past.public_id],
        )
        page = get("PLATFORM", endpoint, {"page": 2, "page_size": 1})
        self.assertEqual(ids(page), [unrelated.public_id])
        self.assertEqual(page.json()["data"]["total"], 2)
        self.assertEqual(
            get("TEACHING", f"teaching/courses/{unrelated.public_id}/analytics/grades").status_code,
            404,
        )
        self.assertEqual(
            get("USER", f"teaching/courses/{current.public_id}/analytics/grades").status_code, 403
        )

    def test_student_withdraw_reapply_approval_and_exit_enforce_course_access(self) -> None:
        teacher_client = Client(enforce_csrf_checks=True)
        teacher_csrf = self._login(teacher_client, portal="TEACHING", identifier=self.teacher.email)
        course = self._create_and_publish(teacher_client, teacher_csrf)
        course_id = course["public_id"]
        student_client = Client(enforce_csrf_checks=True)
        student_csrf = self._login(student_client, portal="USER", identifier=self.student.email)

        def post(
            client: Client,
            portal: str,
            csrf: str,
            path: str,
            payload: dict[str, object],
            key: str,
            version: int | None = None,
        ) -> HttpResponse:
            headers = {
                "HTTP_X_CSRFTOKEN": csrf,
                "HTTP_X_PORTAL": portal,
                "HTTP_IDEMPOTENCY_KEY": key,
                **PROXY_HEADERS,
            }
            if version is not None:
                headers["HTTP_IF_MATCH"] = f'"{version}"'
            return client.post(path, payload, content_type="application/json", **headers)

        def assert_access(allowed: bool) -> None:
            for suffix in (
                "",
                "/chapters",
                "/materials",
                "/announcements",
                "/calendar",
                "/questions",
            ):
                response = student_client.get(
                    f"/api/v2/courses/{course_id}{suffix}", HTTP_X_PORTAL="USER", **PROXY_HEADERS
                )
                self.assertEqual(response.status_code, 200 if allowed else 403, response.content)

        apply_path = f"/api/v2/courses/{course_id}/enrollments"
        invitation_code = self._code(course_id)
        application = post(
            student_client,
            "USER",
            student_csrf,
            apply_path,
            {"invitation_code": invitation_code},
            "lifecycle-apply",
        )
        self.assertEqual(application.status_code, 201, application.content)
        pending = application.json()["data"]
        self.assertEqual(pending["status"], "PENDING")
        assert_access(False)

        withdrawn = post(
            student_client,
            "USER",
            student_csrf,
            f"/api/v2/me/enrollments/{pending['public_id']}/withdraw",
            {},
            "lifecycle-withdraw",
            pending["row_version"],
        )
        self.assertEqual(withdrawn.status_code, 200, withdrawn.content)
        self.assertEqual(withdrawn.json()["data"]["status"], "WITHDRAWN")
        assert_access(False)

        reapplied = post(
            student_client,
            "USER",
            student_csrf,
            apply_path,
            {"invitation_code": invitation_code},
            "lifecycle-reapply",
        )
        self.assertEqual(reapplied.status_code, 201, reapplied.content)
        new_pending = reapplied.json()["data"]
        self.assertEqual(new_pending["cycle_no"], 2)
        assert_access(False)
        review_path = (
            f"/api/v2/teaching/courses/{course_id}/enrollments/{new_pending['public_id']}/review"
        )
        outsider = create_user(
            email="outsider@example.edu", username="outsider", password=self.password
        )
        grant_teacher(outsider)
        outsider_client = Client(enforce_csrf_checks=True)
        outsider_csrf = self._login(outsider_client, portal="TEACHING", identifier=outsider.email)
        forbidden = post(
            outsider_client,
            "TEACHING",
            outsider_csrf,
            review_path,
            {"decision": "APPROVE"},
            "outsider-approve",
            new_pending["row_version"],
        )
        self.assertIn(forbidden.status_code, (403, 404), forbidden.content)
        approved = post(
            teacher_client,
            "TEACHING",
            teacher_csrf,
            review_path,
            {"decision": "APPROVE", "note": "同意选课"},
            "lifecycle-approve",
            new_pending["row_version"],
        )
        self.assertEqual(approved.status_code, 200, approved.content)
        active = approved.json()["data"]
        self.assertEqual(active["status"], "ACTIVE")
        assert_access(True)
        timetable = student_client.get(
            "/api/v2/me/timetable", HTTP_X_PORTAL="USER", **PROXY_HEADERS
        )
        self.assertEqual(timetable.status_code, 200)
        self.assertEqual(
            [row["course_id"] for row in timetable.json()["data"]["classes"]], [course_id]
        )

        check = student_client.get(
            f"/api/v2/me/enrollments/{active['public_id']}/drop-check",
            HTTP_X_PORTAL="USER",
            **PROXY_HEADERS,
        )
        self.assertEqual(check.status_code, 200, check.content)
        self.assertTrue(check.json()["data"]["allowed"])
        dropped = post(
            student_client,
            "USER",
            student_csrf,
            f"/api/v2/me/enrollments/{active['public_id']}/drop",
            {"reason": "选课调整"},
            "lifecycle-drop",
            active["row_version"],
        )
        self.assertEqual(dropped.status_code, 200, dropped.content)
        self.assertEqual(dropped.json()["data"]["status"], "DROPPED")
        assert_access(False)
        active_list = student_client.get(
            "/api/v2/me/enrollments?status=ACTIVE", HTTP_X_PORTAL="USER", **PROXY_HEADERS
        )
        self.assertEqual(active_list.status_code, 200, active_list.content)
        self.assertEqual(active_list.json()["data"], [])

    def test_context_returns_current_term_and_role_aware_courses(self) -> None:
        teacher_client = Client(enforce_csrf_checks=True)
        teacher_csrf = self._login(teacher_client, portal="TEACHING", identifier=self.teacher.email)
        course = self._create_and_publish(teacher_client, teacher_csrf)
        Course.objects.filter(public_id=course["public_id"]).update(term=self.term)

        response = teacher_client.get("/api/v2/context", HTTP_X_PORTAL="TEACHING", **PROXY_HEADERS)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"]["user_role"], "TEACHER")
        self.assertEqual(response.json()["data"]["current_term"]["code"], self.term.code)
        self.assertEqual(response.json()["data"]["courses"][0]["staff_role"], "OWNER")
        self.assertEqual(response.json()["data"]["courses"][0]["id"], course["public_id"])
        self.assertEqual(response.json()["data"]["courses"][0]["code"], course["code"])

        Enrollment.objects.create(
            course=Course.objects.get(public_id=course["public_id"]),
            student=self.student,
            cycle_no=1,
            status=Enrollment.Status.ACTIVE,
            applied_at=timezone.now(),
        )
        student_client = Client(enforce_csrf_checks=True)
        self._login(student_client, portal="USER", identifier=self.student.email)
        student_context = student_client.get(
            "/api/v2/context", HTTP_X_PORTAL="USER", **PROXY_HEADERS
        )
        self.assertEqual(student_context.status_code, 200, student_context.content)
        self.assertEqual(student_context.json()["data"]["user_role"], "STUDENT")
        self.assertEqual(student_context.json()["data"]["courses"][0]["enrollment_role"], "STUDENT")

        teacher_context = teacher_client.get(
            "/api/v2/context", HTTP_X_PORTAL="TEACHING", **PROXY_HEADERS
        )
        self.assertEqual(teacher_context.status_code, 200, teacher_context.content)
        self.assertEqual(teacher_context.json()["data"]["user_role"], "TEACHER")
        self.assertEqual(teacher_context.json()["data"]["courses"][0]["id"], course["public_id"])
        self.assertNotIn("enrollment_role", teacher_context.json()["data"]["courses"][0])

    def test_context_requires_authentication(self) -> None:
        response = Client().get("/api/v2/context", HTTP_X_PORTAL="USER", **PROXY_HEADERS)
        self.assertIn(response.status_code, (401, 403))

    def test_openapi_describes_context_response(self) -> None:
        response = Client().get(
            "/api/v2/schema",
            HTTP_X_PORTAL="USER",
            **PROXY_HEADERS,
        )

        self.assertEqual(response.status_code, 200)
        document = yaml.safe_load(response.content)
        context_response = document["paths"]["/api/v2/context"]["get"]["responses"]["200"]
        self.assertIn("content", context_response)
        self.assertIn("application/json", context_response["content"])

    def test_platform_context_returns_role_without_course_memberships(self) -> None:
        admin_client = Client(enforce_csrf_checks=True)
        self._login(admin_client, portal="PLATFORM", identifier=self.admin.email)

        response = admin_client.get("/api/v2/context", HTTP_X_PORTAL="PLATFORM", **PROXY_HEADERS)

        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(response.json()["data"]["user_role"], "PLATFORM_ADMIN")
        self.assertEqual(response.json()["data"]["current_term"]["code"], self.term.code)
        self.assertEqual(response.json()["data"]["courses"], [])

    def test_platform_freeze_shell_never_changes_course(self) -> None:
        teacher_client = Client(enforce_csrf_checks=True)
        teacher_csrf = self._login(
            teacher_client,
            portal="TEACHING",
            identifier=self.teacher.email,
        )
        course = self._create_and_publish(teacher_client, teacher_csrf)
        admin_client = Client(enforce_csrf_checks=True)
        csrf = self._login(admin_client, portal="PLATFORM", identifier=self.admin.email)

        response = admin_client.post(
            f"/api/v2/platform/courses/{course['public_id']}/freeze",
            {"reason": "compliance check"},
            content_type="application/json",
            HTTP_X_CSRFTOKEN=csrf,
            HTTP_X_PORTAL="PLATFORM",
            HTTP_IDEMPOTENCY_KEY="freeze-shell",
            **PROXY_HEADERS,
        )

        self.assertEqual(response.status_code, 501)
        self.assertEqual(response.json()["error"]["code"], "FEATURE_NOT_AVAILABLE")
        self.assertEqual(Course.objects.get(public_id=course["public_id"]).status, "PUBLISHED")

    def test_openapi_exposes_course_portal_groups(self) -> None:
        response = Client().get(
            "/api/v2/schema",
            HTTP_X_PORTAL="USER",
            **PROXY_HEADERS,
        )
        self.assertEqual(response.status_code, 200)
        document = yaml.safe_load(response.content)
        expected = {
            ("/api/v2/courses", "get"): ("courses", ["USER"]),
            ("/api/v2/me/enrollments", "get"): ("courses", ["USER"]),
            ("/api/v2/teaching/courses", "post"): (
                "teaching-courses",
                ["TEACHING"],
            ),
            ("/api/v2/teaching/courses/{course_id}/enrollments", "get"): (
                "teaching-enrollments",
                ["TEACHING"],
            ),
            ("/api/v2/platform/courses", "get"): (
                "platform-governance",
                ["PLATFORM"],
            ),
        }
        for (path, method), (tag, portals) in expected.items():
            operation = document["paths"][path][method]
            self.assertIn(tag, operation["tags"])
            self.assertEqual(operation["x-portals"], portals)
