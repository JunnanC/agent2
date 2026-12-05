from io import StringIO
from unittest.mock import patch

from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import PlatformAdminAssignment, User
from apps.accounts.tests.helpers import create_user, grant_admin
from apps.courses.content_services import (
    create_import_job,
    execute_import,
    precheck_import,
    precheck_import_job,
)
from apps.courses.content_views import (
    PlatformImportDetailView,
    PlatformImportPrecheckView,
    PlatformImportView,
)
from apps.courses.errors import CourseGrantRequired
from apps.courses.models import CourseStaff, Enrollment
from apps.courses.services import ActorContext, apply_for_course, publish_course
from apps.courses.tasks import run_enrollment_import, run_enrollment_import_precheck
from apps.courses.tests.helpers import create_draft_course, create_teacher
from apps.courses.timetable_views import PlatformTeachingClassMembersView
from apps.courses.views import PlatformCourseListView


class PlatformRosterTests(TestCase):
    def setUp(self):
        self.teacher = create_teacher()
        self.admin = create_user(email="admin@example.edu", username="admin")
        self.assignment = grant_admin(self.admin)
        self.context = ActorContext(self.admin.public_id, "PLATFORM", "a" * 32)
        draft = create_draft_course(self.teacher)
        self.course = publish_course(
            course_id=draft.public_id,
            actor=self.teacher,
            expected_version=draft.row_version,
            context=ActorContext(self.teacher.public_id, "TEACHING", "b" * 32),
        )

    def request(self, method="get", body=None, portal="PLATFORM", actor=None):
        request = getattr(APIRequestFactory(), method)("/", body or {}, format="json")
        request.portal = portal
        force_authenticate(request, user=actor or self.admin)
        return request

    def test_admin_import_precheck_execute_roster_and_activation(self):
        # An existing pending application must also be admitted by the administrator.
        existing = create_user(
            email="student@example.edu", username="20240001", display_name="已有学生"
        )
        User.objects.filter(pk=existing.pk).update(student_number="20240001")
        existing.refresh_from_db()
        apply_for_course(
            course_id=self.course.public_id,
            student=existing,
            application_message="",
            context=ActorContext(existing.public_id, "USER", "c" * 32),
        )
        view = PlatformImportPrecheckView.as_view()
        with patch("apps.courses.content_views.run_enrollment_import_precheck.delay") as queued:
            with self.captureOnCommitCallbacks(execute=True):
                response = view(
                    self.request(
                        "post",
                        {
                            "csv": "student_number,display_name\n"
                            "20240001,已有学生\n20240002,新学生\n20240002,重复\n"
                        },
                    ),
                    course_id=self.course.public_id,
                )
            self.assertEqual(response.status_code, 202)
            job_id = response.data["data"]["public_id"]
            self.assertEqual(queued.call_args.kwargs["portal"], "PLATFORM")
        run_enrollment_import_precheck.run(job_id, self.admin.pk, portal="PLATFORM")
        response = PlatformImportDetailView.as_view()(
            self.request(), course_id=self.course.public_id, job_id=job_id
        )
        self.assertEqual(response.data["data"]["summary"]["errors"], 2)
        self.assertEqual(response.data["data"]["items"][0]["student_number"], "20240001")
        run_enrollment_import.run(job_id, self.admin.pk, portal="PLATFORM")
        self.assertTrue(
            Enrollment.objects.filter(
                course=self.course, student=existing, status="ACTIVE"
            ).exists()
        )
        self.assertFalse(User.objects.filter(student_number="20240002").exists())
        # New student activation codes are visible only to the import creator.
        job = precheck_import(
            course_id=self.course.public_id,
            actor=self.admin,
            rows=StringIO("student_number,display_name\n20240003,新学生\n"),
            filename="roster.csv",
            context=self.context,
        )
        execute_import(job_id=job.public_id, actor=self.admin, context=self.context)
        detail = PlatformImportDetailView.as_view()(
            self.request(), course_id=self.course.public_id, job_id=job.public_id
        )
        self.assertTrue(detail.data["data"]["items"][0]["activation_code"])
        roster = PlatformTeachingClassMembersView.as_view()(
            self.request(), course_id=self.course.public_id
        )
        self.assertEqual(len(roster.data["data"]["members"]), 2)
        self.assertEqual(roster.data["data"]["members"][0]["account_status"], "ACTIVE")
        self.assertFalse(CourseStaff.objects.filter(course=self.course, user=self.admin).exists())

    def test_revoked_admin_and_wrong_portal_cannot_import(self):
        job = create_import_job(
            course_id=self.course.public_id,
            actor=self.admin,
            csv_payload="student_number,display_name\n20240003,新学生\n",
            filename="roster.csv",
            context=self.context,
        )
        PlatformAdminAssignment.objects.filter(pk=self.assignment.pk).update(status="REVOKED")
        with self.assertRaises(CourseGrantRequired):
            precheck_import_job(job_id=job.public_id, actor=self.admin, context=self.context)
        response = PlatformImportView.as_view()(
            self.request(portal="TEACHING", actor=self.teacher), course_id=self.course.public_id
        )
        self.assertEqual(response.status_code, 403)

    def test_course_list_includes_all_active_teaching_staff(self):
        assistant = create_teacher(suffix="assistant")
        CourseStaff.objects.create(
            course=self.course, user=assistant, role="ASSISTANT", status="ACTIVE",
            appointed_at=timezone.now(), appointed_by=self.teacher,
        )
        response = PlatformCourseListView.as_view()(self.request())
        self.assertIn(assistant.public_id, response.data["data"][0]["teaching_staff_ids"])
