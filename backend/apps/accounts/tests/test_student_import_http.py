"""Exercise the deployed request stack, including sessions, CSRF and idempotency."""

import base64
import json
from io import BytesIO
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from openpyxl import Workbook, load_workbook

from apps.accounts.models import StudentAccountActivation, User
from apps.core.models import IdempotencyRecord

from .helpers import create_user, grant_admin

PREVIEW = "/api/v2/platform/student-imports/preview"
IMPORT = "/api/v2/platform/student-imports"
PROXY = {"HTTP_X_PORTAL": "PLATFORM", "HTTP_X_PROXY_CONTEXT": "ingress-v1"}


class StudentImportHttpTests(TestCase):
    def setUp(self):
        self.admin = create_user()
        grant_admin(self.admin)
        self.client = Client(enforce_csrf_checks=True)
        self.client.get("/api/v2/auth/csrf", **PROXY)
        with (
            patch("apps.accounts.views.check_login_rate_limit", return_value="import-http"),
            patch("apps.accounts.views.clear_login_rate_limit"),
        ):
            response = self.client.post(
                "/api/v2/auth/login",
                {"identifier": self.admin.username, "password": "ValidPassword!234"},
                content_type="application/json",
                HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
                **PROXY,
            )
        assert response.status_code == 200, response.content

    def upload(self, *, excel=True):
        rows = [["学生名单"], ["学号", "姓名", "班级"], ["001234", "张三", "软件班"]]
        if not excel:
            return SimpleUploadedFile(
                "students.csv", "\n".join(",".join(row) for row in rows).encode("utf-8")
            )
        workbook = Workbook()
        for row in rows:
            workbook.active.append(row)
        content = BytesIO()
        workbook.save(content)
        return SimpleUploadedFile("students.xlsx", content.getvalue())

    def post(self, path, data, **headers):
        return self.client.post(
            path, data, HTTP_X_CSRFTOKEN=self.client.cookies["csrftoken"].value,
            **PROXY, **headers,
        )

    def test_preview_without_key_accepts_excel_and_csv_without_writing_accounts(self):
        for excel in (True, False):
            response = self.post(PREVIEW, {"file": self.upload(excel=excel)})
            assert response.status_code == 200, response.content
            assert response.json()["data"]["suggested_mapping"] == {
                "student_number": 0, "display_name": 1, "class_name": 2,
            }
            assert response.json()["data"]["row_count"] == 1
        assert User.objects.count() == 1
        assert not StudentAccountActivation.objects.exists()
        assert not IdempotencyRecord.objects.exists()

    def test_preview_with_key_and_header_changes_can_be_repeated(self):
        for header_row in (1, 2, 2):
            response = self.post(
                PREVIEW, {"file": self.upload(), "header_row": header_row},
                HTTP_IDEMPOTENCY_KEY="preview-compatibility",
            )
            assert response.status_code == 200, response.content
            assert response.json()["data"]["header_row"] == header_row
        assert User.objects.count() == 1

    @patch("apps.accounts.services.enqueue_relay_after_commit")
    def test_preview_then_import_exports_excel_and_replays_same_activation(self, relay):
        preview = self.post(PREVIEW, {"file": self.upload()})
        assert preview.status_code == 200, preview.content
        metadata = preview.json()["data"]

        def payload():
            return {
                "file": self.upload(), "header_row": metadata["header_row"],
                "column_mapping": json.dumps(metadata["suggested_mapping"]),
                "activation_required": "true",
            }

        missing = self.post(IMPORT, payload())
        assert missing.status_code == 428
        assert missing.json()["error"]["code"] == "IDEMPOTENCY_KEY_REQUIRED"
        assert User.objects.count() == 1
        first = self.post(IMPORT, payload(), HTTP_IDEMPOTENCY_KEY="import-http-once")
        replay = self.post(IMPORT, payload(), HTTP_IDEMPOTENCY_KEY="import-http-once")
        assert first.status_code == replay.status_code == 200, first.content
        assert first.json() == replay.json()
        result = first.json()["data"]
        assert result["rows"][0]["status"] == "CREATED"
        sheet = load_workbook(BytesIO(base64.b64decode(
            result["activation_excel"]["content_base64"]
        ))).active
        assert sheet["A2"].value == "001234"
        assert sheet["D2"].value == result["rows"][0]["activation_code"]
        assert StudentAccountActivation.objects.count() == 1
        assert User.objects.count() == 2

    def test_preview_still_requires_session_and_csrf(self):
        anonymous = Client(enforce_csrf_checks=True).post(
            PREVIEW, {"file": self.upload()}, **PROXY
        )
        assert anonymous.status_code == 401, anonymous.content
        missing_csrf = self.client.post(PREVIEW, {"file": self.upload()}, **PROXY)
        assert missing_csrf.status_code == 403, missing_csrf.content
        assert missing_csrf.json()["error"]["code"] == "CSRF_FAILED"

    def test_preview_reports_file_errors_after_middleware(self):
        response = self.post(PREVIEW, {"file": SimpleUploadedFile("broken.xlsx", b"bad")})
        assert response.status_code == 400, response.content
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"
