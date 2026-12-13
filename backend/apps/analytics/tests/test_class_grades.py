from base64 import b64decode
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from openpyxl import load_workbook
from rest_framework.test import APIRequestFactory

from apps.accounts.models import User
from apps.analytics.class_grade_views import TeachingClassGradesExportView
from apps.analytics.class_grades import ReleasedExperiment, ReleasedResult, analyze_released_grades

DEADLINE = datetime(2026, 10, 1, tzinfo=UTC)
WEEK = timedelta(days=7)
EXPERIMENTS = [
    ReleasedExperiment(key, title, DEADLINE + offset, DEADLINE + offset + WEEK)
    for key, title, offset in [
        ("P1", "知识点", WEEK * 0),
        ("P2", "编程", WEEK),
        ("P3", "报告", WEEK * 2),
    ]
]


def row(
    pub,
    student,
    score,
    max_score,
    *,
    kind="CHOICE",
    joined=DEADLINE - WEEK,
    status="SUBMITTED",
    expected=True,
):
    return ReleasedResult(
        pub,
        student,
        f"虚构学生 {student}",
        f"{pub}-{student}",
        joined,
        expected,
        status,
        {kind: (Decimal(score), Decimal(max_score))},
    )


RESULTS = [
    row("P1", "A", 20, 20),
    row("P2", "A", 40, 80, kind="PROGRAMMING"),
    row("P1", "B", 20, 20, joined=DEADLINE + timedelta(days=1)),
    row(
        "P2",
        "B",
        1,
        80,
        kind="PROGRAMMING",
        joined=DEADLINE + timedelta(days=1),
        status="NOT_SUBMITTED",
    ),
    row("P3", "B", 0, 50, kind="REPORT", expected=False),
    row("P1", "X", 0, 20, joined=None),
]


class ReleasedGradeTests(SimpleTestCase):
    def test_weights_missing_late_enrollment_and_unmatched(self):
        report = analyze_released_grades(EXPERIMENTS, RESULTS, set(), [])
        first, second = report["students"]
        self.assertEqual((first["rank"], first["percent"], first["failed"]), (1, 60, False))
        self.assertEqual((second["rank"], second["percent"], second["max_score"]), (2, 0, 80))
        self.assertEqual(report["summary"]["completion_rate"], 66.67)
        self.assertEqual(report["summary"]["failure_rate"], 50)
        self.assertEqual(report["results"][-1]["status"], "NOT_SUBMITTED")
        self.assertEqual(
            report["awaiting_confirmation"],
            [{"task_id": "P1-X", "reason": "ENROLLMENT_UNCONFIRMED"}],
        )
        self.assertTrue(report["parts"][1]["suggestion"])

    def test_empty_releases_are_not_zero_grades(self):
        report = analyze_released_grades([], [], set(), [])
        self.assertIsNone(report["summary"]["percent"])
        self.assertIsNone(report["summary"]["completion_rate"])
        self.assertIsNone(report["summary"]["failure_rate"])


class ReleasedGradeExportTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.student_numbers = {"A": "00123456789012345678", "B": None}
        for student_id, student_number in cls.student_numbers.items():
            User.objects.create(
                public_id=student_id,
                email=f"{student_id}@example.test",
                username=student_id,
                display_name=f"虚构学生 {student_id}",
                student_number=student_number,
            )

    def export(self, ids="", *, experiments=EXPERIMENTS, results=RESULTS, course_title="实验课程"):
        view = TeachingClassGradesExportView()
        request = view.initialize_request(APIRequestFactory().get("/", {"publication_ids": ids}))
        request.user = object()
        course = SimpleNamespace(public_id="class-A", title=course_title, code="COURSE-A")
        with (
            patch("apps.analytics.class_grade_views.teaching_course", return_value=course),
            patch(
                "apps.analytics.class_grade_views.current_released_results",
                return_value=(experiments, results, []),
            ),
        ):
            response = view.get(request, "class-A")
        payload = response.data["data"]
        self.assertEqual(payload["filename"], "class-class-A-grades.xlsx")
        return load_workbook(BytesIO(b64decode(payload["content_base64"]))), payload

    def test_exports_one_multiple_and_all_against_same_aggregation(self):
        for ids, expected_experiments, first_max in [
            ("P2", 1, 80),
            ("P1,P2", 2, 100),
            ("", 3, 100),
        ]:
            with self.subTest(ids=ids), self.assertNumQueries(1):
                workbook, _ = self.export(ids)
            self.assertEqual(workbook.sheetnames, ["成绩汇总", "课程实验", "学生实验明细"])
            summary, course, details = workbook.worksheets
            self.assertEqual(course.max_row - 4, expected_experiments)
            self.assertEqual(list(course.values)[1][:3], ("class-A", "实验课程", "COURSE-A"))
            student_header = [
                "学生ID",
                "学号",
                "学生姓名",
                "排名",
                "学生总分",
                "总满分",
                "完成度(%)",
            ]
            self.assertEqual([cell.value for cell in summary[4]], student_header)
            students = [
                dict(zip(student_header, values, strict=True))
                for values in summary.iter_rows(min_row=5, max_row=6, values_only=True)
            ]
            self.assertEqual(students[0]["总满分"], first_max)
            self.assertEqual([student["排名"] for student in students], [1, 2])
            expected_scores = [40, 0] if ids == "P2" else [60, 0]
            self.assertEqual([student["学生总分"] for student in students], expected_scores)
            self.assertEqual([student["学生ID"] for student in students], ["A", "B"])
            self.assertNotIn("总评(%)", [cell.value for row in summary for cell in row])
            for sheet in workbook:
                self.assertIsNone(sheet.auto_filter.ref)
            for student in students:
                sid = student["学生ID"]
                self.assertEqual(student["学号"], self.student_numbers[sid])
                self.assertEqual(student["学生姓名"], f"虚构学生 {sid}")
            self.assertEqual(summary["B5"].data_type, "s")
            self.assertEqual(summary["B5"].number_format, "@")
            headers = [cell.value for cell in details[1]]
            self.assertEqual(
                headers,
                ["实验ID", "实验名称", "学生ID", "学号", "学生姓名", "提交状态", "实得分", "满分"],
            )
            expected_rows = analyze_released_grades(
                EXPERIMENTS, RESULTS, set(filter(None, ids.split(","))), []
            )["results"]
            self.assertEqual(details.max_row - 1, len(expected_rows))
            for values, expected in zip(
                details.iter_rows(min_row=2, values_only=True), expected_rows, strict=True
            ):
                record = dict(zip(headers, values, strict=True))
                sid = record["学生ID"]
                self.assertEqual(record["学号"], self.student_numbers[sid])
                self.assertEqual(record["学生姓名"], f"虚构学生 {sid}")
                self.assertEqual(record["实得分"], expected["score"])
                self.assertEqual(record["满分"], expected["max_score"])
                self.assertIn(
                    record["实验ID"],
                    [
                        e.publication_id
                        for e in EXPERIMENTS
                        if not ids or e.publication_id in ids.split(",")
                    ],
                )
                self.assertEqual(
                    record["实验名称"],
                    next(e.title for e in EXPERIMENTS if e.publication_id == record["实验ID"]),
                )
            self.assertIn(
                "未提交", [row[5] for row in details.iter_rows(min_row=2, values_only=True)]
            )
            self.assertEqual(details.freeze_panes, "A2")
            self.assertEqual(summary.freeze_panes, "A5")
            self.assertEqual(course.freeze_panes, "A5")
            if not ids:
                self.assertIn("P1-X", [cell.value for row in summary for cell in row])

    def test_empty_export_keeps_three_named_sheets_and_headers(self):
        with self.assertNumQueries(0):
            workbook, _ = self.export(experiments=[], results=[])
        self.assertEqual(workbook.sheetnames, ["成绩汇总", "课程实验", "学生实验明细"])
        self.assertEqual(workbook["学生实验明细"].max_row, 1)
        self.assertIsNone(workbook["成绩汇总"]["A2"].value)
        self.assertEqual(workbook["成绩汇总"]["C2"].value, 0)

    def test_formula_like_names_are_literal_text_in_every_sheet(self):
        formula = '=HYPERLINK("https://example.test","text")'
        experiment = replace(EXPERIMENTS[0], title=formula)
        result = replace(RESULTS[0], student_name=formula)
        workbook, _ = self.export(experiments=[experiment], results=[result], course_title=formula)
        for sheet, address in [
            ("成绩汇总", "C5"),
            ("课程实验", "B2"),
            ("课程实验", "B5"),
            ("学生实验明细", "B2"),
            ("学生实验明细", "E2"),
        ]:
            self.assertEqual(workbook[sheet][address].value, formula)
            self.assertEqual(workbook[sheet][address].data_type, "s")
        self.assertEqual(workbook["学生实验明细"]["D2"].value, self.student_numbers["A"])
