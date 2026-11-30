from unittest.mock import patch

from django.test import TestCase

from ..content_services import create_copy_job, execute_copy_job
from ..services import COURSE_CODE_LENGTH, ActorContext
from .helpers import create_draft_course, create_teacher


class CourseCodeTests(TestCase):
    def setUp(self) -> None:
        self.owner = create_teacher()

    def test_generated_codes_have_fixed_length_and_are_unique(self) -> None:
        codes = [create_draft_course(self.owner, code="").code for _ in range(5)]
        self.assertEqual(len(set(codes)), 5)
        for code in codes:
            self.assertEqual(len(code), COURSE_CODE_LENGTH)
            self.assertRegex(code, r"^C[A-HJ-NP-Z2-9]{9}$")

    def test_generated_code_collision_retries(self) -> None:
        create_draft_course(self.owner, code="CAAAAAAAAA")
        with patch("apps.courses.services.secrets.choice", side_effect=list("A" * 9 + "B" * 9)):
            course = create_draft_course(self.owner, code="")
        self.assertEqual(course.code, "CBBBBBBBBB")

    def test_manual_and_historical_codes_are_preserved(self) -> None:
        historical = create_draft_course(self.owner, code="C2026112010060593375102CD16B1")
        manual = create_draft_course(self.owner, code=" algo-py-2026f ")
        historical.refresh_from_db()
        self.assertEqual(historical.code, "C2026112010060593375102CD16B1")
        self.assertEqual(manual.code, "ALGO-PY-2026F")

    def test_copy_also_generates_a_fixed_code_and_retries_collisions(self) -> None:
        source = create_draft_course(self.owner, code="CAAAAAAAAA")
        context = ActorContext(self.owner.public_id, "TEACHING", "c" * 32)
        job = create_copy_job(
            course_id=source.public_id, actor=self.owner, options={}, context=context
        )
        with patch("apps.courses.services.secrets.choice", side_effect=list("A" * 9 + "B" * 9)):
            copied = execute_copy_job(job_id=job.public_id, actor=self.owner, context=context)
        self.assertEqual(copied.target_course.code, "CBBBBBBBBB")
        repeated = execute_copy_job(job_id=job.public_id, actor=self.owner, context=context)
        self.assertEqual(repeated.target_course_id, copied.target_course_id)
