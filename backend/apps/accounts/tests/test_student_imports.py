from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.models import User
from apps.accounts.selectors import user_by_login
from apps.accounts.services import ActorContext, authenticate_credentials
from apps.accounts.student_import_views import PlatformStudentImportView
from apps.accounts.student_imports import import_students, student_file_csv
from apps.core.models import AuditLog, IdempotencyRecord

from .helpers import create_user, grant_admin

HEADER = "student_number,email,display_name,password\n"
PASSWORD = "Student-2026!abc"


class StudentImportTests(TestCase):
    def setUp(self):
        self.admin = create_user()
        grant_admin(self.admin)
        self.context = ActorContext(self.admin.public_id, "PLATFORM", "a" * 32)

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_mixed_batch_duplicate_password_and_login_compatibility(self, relay):
        rows = import_students(
            csv_payload=HEADER
            + (
                f"2026001,one@example.edu,One,{PASSWORD}\n"
                f"2026001,two@example.edu,Duplicate,{PASSWORD}\n"
                "2026002,two@example.edu,Weak,short\n"
                f"2026003,three@example.edu,Three,{PASSWORD}\n"
            ),
            context=self.context,
        )
        assert [row["status"] for row in rows] == ["CREATED", "FAILED", "FAILED", "CREATED"]
        assert rows[1]["error"] == "duplicate_identifier"
        assert PASSWORD not in str(rows)
        user = User.objects.get(student_number="2026001")
        for identifier in ("2026001", "one@example.edu"):
            assert authenticate_credentials(identifier, PASSWORD) == user
        assert user_by_login(self.admin.email) == self.admin
        assert user_by_login(self.admin.username) == self.admin
        assert not User.objects.filter(student_number="2026002").exists()

    def test_ambiguous_legacy_identity_fails_closed(self):
        other = create_user(email="other@example.edu", username="other")
        User.objects.filter(pk=other.pk).update(student_number=self.admin.username)
        assert user_by_login(self.admin.username) is None

    def test_api_permissions_and_idempotent_replay(self):
        factory = APIRequestFactory()
        payload = {"csv": HEADER + f"2026010,new@example.edu,New,{PASSWORD}\n"}

        def request(portal, key):
            req = factory.post("/api/v2/platform/student-imports", payload, format="json")
            req.portal = portal
            req.trace_id = "a" * 32
            req.idempotency_key = key
            force_authenticate(req, user=self.admin)
            return PlatformStudentImportView.as_view()(req)

        assert request("USER", "wrong-portal").status_code == 403
        with patch("apps.accounts.services.enqueue_relay_after_commit"):
            first = request("PLATFORM", "batch-1")
            second = request("PLATFORM", "batch-1")
        assert first.status_code == second.status_code == 200
        assert first.data == second.data
        assert User.objects.filter(student_number="2026010").count() == 1
        assert PASSWORD not in str(list(IdempotencyRecord.objects.values()))

    def test_bad_headers_and_size_reject_without_creating_accounts(self):
        from rest_framework.exceptions import ValidationError

        for csv in ("email,password\nx@y.edu,test", HEADER, HEADER + "x,y,z,p\n" * 501):
            with self.assertRaises(ValidationError):
                import_students(csv_payload=csv, context=self.context)
        assert User.objects.count() == 1

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_two_columns_preserve_numbers_and_report_each_row(self, relay):
        rows = import_students(
            csv_payload="\ufeff学生学号,学生姓名\n001234,张三\n001234,同学\n001235,\n!错误,李四\n001236,王五\n",
            initial_password=PASSWORD,
            context=self.context,
        )
        assert [row["status"] for row in rows] == [
            "CREATED",
            "FAILED",
            "FAILED",
            "FAILED",
            "CREATED",
        ]
        assert [row.get("error") for row in rows[1:4]] == [
            "duplicate_identifier",
            "invalid_display_name",
            "STUDENT_NUMBER_INVALID",
        ]
        student = User.objects.get(student_number="001234")
        assert student.display_name == "张三"
        assert student.username == "001234"
        assert student.email.endswith("@students.invalid")
        assert authenticate_credentials("001234", PASSWORD) == student
        assert PASSWORD not in str(rows)
        assert PASSWORD not in str(list(AuditLog.objects.values()))

    def test_two_columns_require_valid_batch_password(self):
        from apps.accounts.errors import PasswordInvalid

        for password in (None, "", "x" * 257):
            with self.assertRaises(ValidationError):
                import_students(
                    csv_payload="学号,姓名\n2026001,张三",
                    context=self.context,
                    initial_password=password,
                )
        with self.assertRaises(PasswordInvalid):
            import_students(
                csv_payload="student_number,display_name\n2026001,张三",
                context=self.context,
                initial_password="short",
            )
        assert User.objects.count() == 1

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_excel_multipart_import_and_replay(self, relay):
        workbook = Workbook()
        workbook.active.append(["学生学号", "学生姓名"])
        workbook.active.append(["001234", "张三"])
        workbook.active.append(["001235"])
        content = BytesIO()
        workbook.save(content)
        factory = APIRequestFactory()

        def request(portal="PLATFORM", key="xlsx-batch", password=PASSWORD):
            req = factory.post(
                "/api/v2/platform/student-imports",
                {
                    "file": SimpleUploadedFile("students.xlsx", content.getvalue()),
                    "initial_password": password,
                },
                format="multipart",
            )
            req.portal, req.trace_id, req.idempotency_key = portal, "a" * 32, key
            force_authenticate(req, user=self.admin)
            return PlatformStudentImportView.as_view()(req)

        assert request(portal="USER").status_code == 403
        first = request()
        assert first.status_code == 200, first.data
        assert first.data["data"]["rows"][0]["display_name"] == "张三"
        assert first.data["data"]["rows"][1]["error"] == "invalid_display_name"
        assert request().data == first.data
        assert request(password="Another-Password!2026").status_code == 422
        assert User.objects.filter(student_number="001234").count() == 1
        assert PASSWORD not in str(list(IdempotencyRecord.objects.values()))

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_csv_upload_encodings_and_header_aliases(self, relay):
        for encoding, header, number in (
            ("utf-8-sig", "学生学号,学生姓名", "001234"),
            ("gb18030", "学号,姓名", "001235"),
            ("utf-8", "display_name,student_number", "001236"),
        ):
            row = f"张三,{number}" if header.startswith("display") else f"{number},张三"
            upload = SimpleUploadedFile("名单.csv", f"{header}\n{row}".encode(encoding))
            result = import_students(
                csv_payload=student_file_csv(upload),
                context=self.context,
                initial_password=PASSWORD,
            )
            assert result[0]["status"] == "CREATED"

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_csv_result_uses_file_line_number_after_blank_lines(self, relay):
        result = import_students(
            csv_payload="学生学号,学生姓名\n\n001234,张三\n\n001234,重复\n",
            context=self.context, initial_password=PASSWORD,
        )
        assert [row["row_number"] for row in result] == [3, 5]

    def test_upload_bounds_formats_and_duplicate_headers(self):
        for name, content in (
            ("students.csv", b"x" * (1024 * 1024 + 1)),
            ("students.xls", b"invalid"),
            ("students.xlsx", b"invalid"),
        ):
            with self.assertRaises(ValidationError):
                student_file_csv(SimpleUploadedFile(name, content))
        for payload in (
            "学号,学生学号\n001,002",
            "学生学号,学生姓名\n" + "001,张三\n" * 501,
            "学生学号,学生姓名\n001,张三,多余",
            '学生学号,学生姓名\n"001,张三',
        ):
            with self.assertRaises(ValidationError):
                import_students(
                    csv_payload=payload, context=self.context, initial_password=PASSWORD
                )
        workbook = Workbook()
        workbook.active.append(["学生学号", "学生姓名"])
        workbook.active.append(["=1+1", "张三"])
        content = BytesIO()
        workbook.save(content)
        with self.assertRaises(ValidationError):
            student_file_csv(SimpleUploadedFile("students.xlsx", content.getvalue()))
        assert User.objects.count() == 1
