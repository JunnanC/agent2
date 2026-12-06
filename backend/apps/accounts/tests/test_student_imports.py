import base64
import json
import os
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth.hashers import is_password_usable
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from openpyxl import Workbook, load_workbook
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIRequestFactory, force_authenticate

from apps.accounts.errors import InvalidVerificationToken
from apps.accounts.models import StudentAccountActivation, User
from apps.accounts.selectors import user_by_login
from apps.accounts.services import ActorContext, authenticate_credentials
from apps.accounts.student_import_views import (
    PlatformStudentImportPreviewView,
    PlatformStudentImportView,
)
from apps.accounts.student_imports import import_students, student_file_csv, student_file_preview
from apps.core.models import AuditLog, IdempotencyRecord
from apps.courses.student_activation import activate_student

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
            context=self.context,
            initial_password=PASSWORD,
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


class MappedStudentImportTests(TestCase):
    def setUp(self):
        self.admin = create_user()
        grant_admin(self.admin)
        self.context = ActorContext(self.admin.public_id, "PLATFORM", "a" * 32)

    def workbook(self):
        workbook = Workbook()
        sheet = workbook.active
        sheet.append(["学生信息登记表"])
        sheet.append([])
        sheet.append(["编号", "校内编号", "同学", "教学班", "忽略此列"])
        sheet.append([1, "001234", "张三", "软件 1 班", "=1+1"])
        sheet.append([2, "001234", "重复", "软件 1 班"])
        sheet.append([])
        sheet.append([3, "001235", "", "软件 2 班"])
        sheet.append([4, 1236, "李四", "软件 2 班"])
        sheet["B8"].number_format = "000000"
        workbook.create_sheet("空表")
        content = BytesIO()
        workbook.save(content)
        return content.getvalue()

    def request(self, content, *, preview=False, portal="PLATFORM", key="mapped-once", **options):
        data = {"file": SimpleUploadedFile("students.xlsx", content), **options}
        if isinstance(data.get("column_mapping"), dict):
            data["column_mapping"] = json.dumps(data["column_mapping"])
        req = APIRequestFactory().post(
            "/api/v2/platform/student-imports" + ("/preview" if preview else ""),
            data,
            format="multipart",
        )
        req.portal, req.trace_id, req.idempotency_key = portal, "a" * 32, key
        force_authenticate(req, user=self.admin)
        view = PlatformStudentImportPreviewView if preview else PlatformStudentImportView
        return view.as_view()(req)

    def test_preview_accepts_arbitrary_headers_and_empty_sheet_without_creating(self):
        response = self.request(self.workbook(), preview=True, header_row=3)
        assert response.status_code == 200, response.data
        data = response.data["data"]
        assert data["header_row"] == 3
        assert data["columns"][1]["label"] == "校内编号"
        assert data["row_count"] == 4
        assert data["preview_rows"][-1]["values"][1] == "001236"
        assert (
            self.request(self.workbook(), preview=True, sheet_index=1).data["data"]["columns"] == []
        )
        assert self.request(self.workbook(), preview=True, portal="TEACHING").status_code == 403
        assert User.objects.count() == 1

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_mapping_activation_export_and_idempotent_replay(self, relay):
        content = self.workbook()
        options = {
            "header_row": 3,
            "activation_required": "true",
            "column_mapping": {"student_number": 1, "display_name": 2, "class_name": 3},
        }
        first = self.request(content, **options)
        assert first.status_code == 200, first.data
        assert self.request(content, **options).data == first.data
        changed = {**options, "column_mapping": {"student_number": 0, "display_name": 2}}
        assert self.request(content, **changed).status_code == 422
        rows = first.data["data"]["rows"]
        assert [row["row_number"] for row in rows] == [4, 5, 7, 8]
        assert [row["status"] for row in rows] == ["CREATED", "FAILED", "FAILED", "CREATED"]
        assert "activation_code" not in rows[1]
        user = User.objects.get(student_number="001234")
        assert not is_password_usable(user.password)
        assert user.student_activation.class_name == "软件 1 班"
        excel = first.data["data"]["activation_excel"]
        workbook = load_workbook(BytesIO(base64.b64decode(excel["content_base64"])))
        sheet = workbook.active
        assert sheet.max_row == 3
        assert sheet["A2"].value == "001234"
        assert sheet["A3"].value == "001236"
        assert sheet["C2"].value == "软件 1 班"
        assert sheet["D2"].value == rows[0]["activation_code"]
        assert sheet["A2"].data_type == "s"
        assert sheet["E2"].is_date
        assert User.objects.count() == 3
        code = rows[0]["activation_code"]
        for invalid_number, invalid_code in (("001236", code), ("001234", code + "x")):
            with self.assertRaises(InvalidVerificationToken):
                activate_student(
                    student_number=invalid_number,
                    code=invalid_code,
                    password=PASSWORD,
                    context=self.context,
                )
        activate_student(
            student_number="001234", code=code, password=PASSWORD, context=self.context
        )
        assert authenticate_credentials("001234", PASSWORD) == user
        with self.assertRaises(InvalidVerificationToken):
            activate_student(
                student_number="001234", code=code, password=PASSWORD, context=self.context
            )
        StudentAccountActivation.objects.filter(user__student_number="001236").update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(InvalidVerificationToken):
            activate_student(
                student_number="001236",
                code=rows[-1]["activation_code"],
                password=PASSWORD,
                context=self.context,
            )

    def test_invalid_mappings_and_formulas_are_rejected_before_creation(self):
        for mapping in (
            {},
            {"student_number": 1},
            {"student_number": 1, "display_name": 1},
            {"student_number": 99, "display_name": 2},
            {"student_number": True, "display_name": 2},
            {"student_number": 1, "display_name": 4},
            {"student_number": 1, "display_name": 2, "password": 3},
            [],
        ):
            response = self.request(
                self.workbook(), header_row=3, activation_required="true", column_mapping=mapping
            )
            assert response.status_code == 400, response.data
        assert User.objects.count() == 1

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_csv_mapping_duplicate_labels_extra_columns_and_formula_like_text(self, relay):
        upload = SimpleUploadedFile(
            "学生.csv", "标题\n编号,编号,分组,忽略\n001234,=姓名,软件班,任意".encode()
        )
        payload = student_file_csv(
            upload,
            header_row=2,
            column_mapping={"student_number": 0, "display_name": 1, "class_name": 2},
        )
        result = import_students(
            csv_payload=payload, context=self.context, activation_required=True
        )
        assert result[0]["display_name"] == "=姓名"
        from apps.accounts.student_imports import activation_excel

        exported = activation_excel(result)
        workbook = load_workbook(BytesIO(base64.b64decode(exported["content_base64"])))
        assert workbook.active["B2"].data_type == "s"

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_provided_workbook(self, relay):
        source = os.environ.get("STUDENT_IMPORT_REGRESSION_FILE")
        if not source:
            self.skipTest("Set STUDENT_IMPORT_REGRESSION_FILE to check a local workbook")
        path = Path(source)
        preview = student_file_preview(SimpleUploadedFile(path.name, path.read_bytes()))
        assert preview["header_row"] == 3
        assert preview["suggested_mapping"] == {
            "student_number": 1,
            "display_name": 2,
            "class_name": 3,
        }
        response = self.request(
            path.read_bytes(),
            header_row=3,
            activation_required="true",
            column_mapping=preview["suggested_mapping"],
        )
        assert response.status_code == 200, response.data
        assert all(row["status"] == "CREATED" for row in response.data["data"]["rows"])
        assert len(response.data["data"]["rows"]) == preview["row_count"]
