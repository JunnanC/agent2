"""Bounded platform-only batch provisioning; passwords never enter results or audit."""

import csv
import io
import zipfile
from contextlib import closing
from uuid import uuid4
from xml.etree.ElementTree import ParseError

from django.db import IntegrityError, transaction
from django.db.models import Q
from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError

from apps.core.errors import CoreError

from .models import User
from .security import normalize_student_number, validate_new_password
from .serializers import UserCreateSerializer
from .services import ActorContext, create_user

MAX_FILE_SIZE = 1024 * 1024
HEADER_ALIASES = {
    "学生学号": "student_number",
    "学号": "student_number",
    "学生姓名": "display_name",
    "姓名": "display_name",
}


def student_file_csv(upload) -> str:
    """Normalize uploads before hashing the idempotent request; never store the file."""
    if upload.size > MAX_FILE_SIZE:
        raise ValidationError({"file": "文件不能超过 1 MiB"})
    content = upload.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise ValidationError({"file": "文件不能超过 1 MiB"})
    suffix = upload.name.rsplit(".", 1)[-1].lower()
    if suffix == "csv":
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValidationError({"file": "CSV 编码无法识别，请另存为 UTF-8 CSV"})
    if suffix != "xlsx":
        raise ValidationError({"file": "请选择 .xlsx 或 .csv 文件"})
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 10 * MAX_FILE_SIZE:
                raise ValueError("expanded workbook too large")
        with closing(load_workbook(io.BytesIO(content), read_only=True)) as workbook:
            sheet = workbook.worksheets[0]
            sheet.reset_dimensions()
            output = io.StringIO()
            writer = csv.writer(output)
            width = 0
            for index, cells in enumerate(sheet.iter_rows()):
                if index > 500 or len(cells) > 4:
                    raise ValueError("需要 1–500 行，且仅包含模板字段")
                if any(cell.data_type == "f" for cell in cells):
                    raise ValueError("请将公式转换为文本后导入")
                values = ["" if cell.value is None else str(cell.value) for cell in cells]
                if index == 0:
                    while values and not values[-1]:
                        values.pop()
                    width = len(values)
                elif any(values[width:]):
                    raise ValueError("多余列包含内容")
                writer.writerow((values + [""] * width)[:width])
            return output.getvalue()
    except (ValueError, OSError, KeyError, IndexError, ParseError, zipfile.BadZipFile) as exc:
        raise ValidationError({
            "file": "无法读取 Excel 文件，请检查文件格式、公式及行数（最多 500 名）"
        }) from exc


def import_students(
    *, csv_payload: str, context: ActorContext, initial_password: str | None = None
) -> list[dict]:
    if len(csv_payload.encode("utf-8")) > 1024 * 1024:
        raise ValidationError({"csv": "最多 1 MiB"})
    reader = csv.DictReader(io.StringIO(csv_payload.lstrip("\ufeff")), strict=True)
    simple = {"student_number", "display_name"}
    legacy = simple | {"email", "password"}
    try:
        headers = [
            HEADER_ALIASES.get(value.strip(), value.strip()) for value in (reader.fieldnames or [])
        ]
        if set(headers) not in (simple, legacy) or len(headers) != len(set(headers)):
            raise ValidationError({"csv": "表头须为“学生学号,学生姓名”（或学号,姓名）"})
        reader.fieldnames = headers
        rows = []
        for row in reader:
            rows.append((reader.line_num, row))
            if len(rows) > 500:
                raise ValidationError({"csv": "每次最多导入 500 名学生"})
    except csv.Error as exc:
        raise ValidationError({"csv": "CSV 格式无效"}) from exc
    if not rows or len(rows) > 500 or any(None in row or None in row.values() for _, row in rows):
        raise ValidationError({"csv": "需要 1–500 行且每行字段完整"})
    if set(headers) == simple:
        if not initial_password or len(initial_password) > 256:
            raise ValidationError({"initial_password": "请设置统一初始密码（最多 256 位）"})
        validate_new_password(initial_password)
    results = []
    for row_number, row in rows:
        number = row["student_number"].strip().casefold()
        name = row["display_name"].strip()
        result = {
            "row_number": row_number,
            "student_number": number,
            "display_name": name,
            "status": "FAILED",
        }
        try:
            with transaction.atomic():
                normalize_student_number(number)
                if not name or len(name) > 64:
                    result["error"] = "invalid_display_name"
                elif User.objects.filter(Q(student_number=number) | Q(username=number)).exists():
                    result["error"] = "duplicate_identifier"
                else:
                    serializer = UserCreateSerializer(
                        data={
                            "username": number,
                            "email": row.get("email", f"{uuid4().hex}@students.invalid"),
                            "display_name": name,
                            "password": row.get("password", initial_password),
                        }
                    )
                    serializer.is_valid(raise_exception=True)
                    user = create_user(context=context, **serializer.validated_data)
                    User.objects.filter(pk=user.pk).update(student_number=number)
                    result.update(status="CREATED", user_id=user.public_id)
        except (CoreError, ValidationError, IntegrityError) as exc:
            # Return codes only: validation details may contain supplied credentials.
            result["error"] = getattr(exc, "code", "invalid_row")
        results.append(result)
    return results
