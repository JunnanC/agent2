"""Bounded platform-only batch provisioning; passwords never enter results or audit."""

import base64
import csv
import io
import re
import zipfile
from contextlib import closing
from datetime import datetime
from uuid import uuid4
from xml.etree.ElementTree import ParseError
from zoneinfo import ZoneInfo

from django.contrib.auth.hashers import make_password
from django.db import IntegrityError, transaction
from django.db.models import Q
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from rest_framework.exceptions import ValidationError

from apps.core.errors import CoreError

from .models import User
from .security import normalize_student_number, validate_new_password
from .serializers import UserCreateSerializer
from .services import ActorContext, create_user, create_user_with_password_hash
from .student_activation import issue_student_activation

MAX_FILE_SIZE = 1024 * 1024
HEADER_ALIASES = {
    "学生学号": "student_number",
    "学号": "student_number",
    "学生姓名": "display_name",
    "姓名": "display_name",
    "student_number": "student_number",
    "display_name": "display_name",
    "email": "email",
    "password": "password",
    "班级": "class_name",
    "专业班级": "class_name",
    "class_name": "class_name",
}
MAX_WORKSHEET_ROWS = 550
MAX_HEADER_ROWS = 20


def _cell_text(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def read_student_table(upload, *, sheet_index: int = 0) -> dict:
    """Read bounded tabular data without requiring any particular column names."""
    if upload.size > MAX_FILE_SIZE:
        raise ValidationError({"file": "文件不能超过 1 MiB"})
    content = upload.read(MAX_FILE_SIZE + 1)
    if len(content) > MAX_FILE_SIZE:
        raise ValidationError({"file": "文件不能超过 1 MiB"})
    suffix = upload.name.rsplit(".", 1)[-1].lower()
    formulas = set()
    if suffix == "csv":
        decoded = None
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                decoded = content.decode(encoding)
                break
            except UnicodeDecodeError:
                continue
        if decoded is None:
            raise ValidationError({"file": "CSV 编码无法识别，请另存为 UTF-8 CSV"})
        try:
            rows = []
            for row in csv.reader(io.StringIO(decoded), strict=True):
                if len(rows) >= MAX_WORKSHEET_ROWS or len(row) > 100:
                    raise ValidationError({
                        "file": "文件最多 550 行、100 列，每次最多导入 500 名学生"
                    })
                rows.append([value.strip() for value in row])
        except csv.Error as exc:
            raise ValidationError({"file": "CSV 格式无效，请检查引号和分隔符"}) from exc
        sheets = [{"index": 0, "name": "CSV"}]
        if sheet_index != 0:
            raise ValidationError({"sheet_index": "工作表不存在"})
    elif suffix == "xlsx":
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                if sum(item.file_size for item in archive.infolist()) > 10 * MAX_FILE_SIZE:
                    raise ValidationError({"file": "Excel 解压后不能超过 10 MiB"})
            with closing(load_workbook(io.BytesIO(content), read_only=True)) as workbook:
                sheets = [
                    {"index": i, "name": sheet.title} for i, sheet in enumerate(workbook.worksheets)
                ]
                if not 0 <= sheet_index < len(sheets):
                    raise ValidationError({"sheet_index": "工作表不存在"})
                sheet = workbook.worksheets[sheet_index]
                if (sheet.max_row or 0) > MAX_WORKSHEET_ROWS or (sheet.max_column or 0) > 100:
                    raise ValidationError({
                        "file": "工作表最多 550 行、100 列，每次最多导入 500 名学生"
                    })
                sheet.reset_dimensions()
                rows = []
                for row_index, cells in enumerate(
                    sheet.iter_rows(max_row=MAX_WORKSHEET_ROWS + 1, max_col=101)
                ):
                    if any(cell.value is not None for cell in cells) and (
                        row_index >= MAX_WORKSHEET_ROWS or cells[100].value is not None
                    ):
                        raise ValidationError({"file": "工作表最多 550 行、100 列"})
                    values = []
                    for column_index, cell in enumerate(cells):
                        if cell.data_type == "f":
                            formulas.add((row_index, column_index))
                        value = _cell_text(cell.value)
                        if (
                            isinstance(cell.value, (int, float))
                            and re.fullmatch(r"0{2,32}", cell.number_format)
                            and value.isdigit()
                        ):
                            value = value.zfill(len(cell.number_format))
                        values.append(value)
                    rows.append(values)
        except (ValueError, OSError, KeyError, IndexError, ParseError, zipfile.BadZipFile) as exc:
            raise ValidationError({"file": "无法读取 Excel，请上传有效的 .xlsx 文件"}) from exc
    else:
        raise ValidationError({"file": "请选择 .xlsx 或 .csv 文件"})
    while rows and not any(rows[-1]):
        rows.pop()
    width = max((i + 1 for row in rows for i, value in enumerate(row) if value), default=0)
    rows = [(row + [""] * width)[:width] for row in rows]
    return {"sheets": sheets, "sheet_index": sheet_index, "rows": rows, "formulas": formulas}


def _suggest_mapping(headers: list[str]) -> dict[str, int]:
    matches: dict[str, list[int]] = {}
    for index, value in enumerate(headers):
        target = HEADER_ALIASES.get("".join(value.split()).casefold())
        if target:
            matches.setdefault(target, []).append(index)
    return {target: indexes[0] for target, indexes in matches.items() if len(indexes) == 1}


def student_file_preview(upload, *, sheet_index: int = 0, header_row: int | None = None) -> dict:
    table = read_student_table(upload, sheet_index=sheet_index)
    rows = table["rows"]
    if not rows:
        return {
            **{key: table[key] for key in ("sheets", "sheet_index")},
            "header_row": 1,
            "total_rows": 0,
            "row_count": 0,
            "columns": [],
            "preview_rows": [],
            "suggested_mapping": {},
        }
    if header_row is None:
        header_row = next(
            (
                i + 1
                for i, row in enumerate(rows[:MAX_HEADER_ROWS])
                if {"student_number", "display_name"} <= _suggest_mapping(row).keys()
            ),
            next(i + 1 for i, row in enumerate(rows) if any(row)),
        )
    if not 1 <= header_row <= len(rows):
        raise ValidationError({"header_row": "表头行超出工作表范围"})
    data = [
        {"row_number": i + 1, "values": row}
        for i, row in enumerate(rows)
        if i >= header_row and any(row)
    ]
    headers = rows[header_row - 1]
    return {
        "sheets": table["sheets"],
        "sheet_index": sheet_index,
        "header_row": header_row,
        "total_rows": len(rows),
        "row_count": len(data),
        "columns": [
            {"index": i, "label": value or f"未命名列 {i + 1}"} for i, value in enumerate(headers)
        ],
        "preview_rows": data[:5],
        "suggested_mapping": _suggest_mapping(headers),
    }


def student_file_csv(
    upload,
    *,
    sheet_index: int = 0,
    header_row: int | None = None,
    column_mapping: dict | None = None,
) -> str:
    # Preserve the strict historical CSV API. The mapped API accepts arbitrary headers.
    if column_mapping is None and upload.name.lower().endswith(".csv"):
        content = upload.read(MAX_FILE_SIZE + 1)
        if len(content) > MAX_FILE_SIZE:
            raise ValidationError({"file": "文件不能超过 1 MiB"})
        for encoding in ("utf-8-sig", "gb18030"):
            try:
                return content.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValidationError({"file": "CSV 编码无法识别，请另存为 UTF-8 CSV"})
    table = read_student_table(upload, sheet_index=sheet_index)
    rows = table["rows"]
    if header_row is None:
        header_row = next(
            (
                i + 1
                for i, row in enumerate(rows[:MAX_HEADER_ROWS])
                if {"student_number", "display_name"} <= _suggest_mapping(row).keys()
            ),
            0,
        )
    if not 1 <= header_row <= len(rows):
        raise ValidationError({"header_row": "请选择包含列名的表头行，再设置字段映射"})
    mapping = (
        column_mapping if column_mapping is not None else _suggest_mapping(rows[header_row - 1])
    )
    allowed = {"student_number", "display_name", "class_name"}
    if column_mapping is None:
        allowed |= {"email", "password"}
    if (
        not isinstance(mapping, dict)
        or not {"student_number", "display_name"} <= mapping.keys()
        or not mapping.keys() <= allowed
    ):
        raise ValidationError({"column_mapping": "请映射学生学号和学生姓名，可选专业班级"})
    if any(
        type(value) is not int or not 0 <= value < len(rows[header_row - 1])
        for value in mapping.values()
    ) or len(set(mapping.values())) != len(mapping):
        raise ValidationError({"column_mapping": "字段须选择有效列，且不能重复使用同一列"})
    if bool("email" in mapping) != bool("password" in mapping):
        raise ValidationError({"column_mapping": "邮箱和密码列必须同时提供"})
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(list(mapping))
    for _ in range(header_row - 1):
        writer.writerow([])
    imported = 0
    for index, row in enumerate(rows[header_row:], start=header_row):
        if not any(row):
            writer.writerow([])
            continue
        for column in mapping.values():
            if (index, column) in table["formulas"]:
                raise ValidationError({"file": f"第 {index + 1} 行导入列含公式，请转换为文本"})
        imported += 1
        if imported > 500:
            raise ValidationError({"file": "每次最多导入 500 名学生"})
        writer.writerow([row[column] for column in mapping.values()])
    if not imported:
        raise ValidationError({"file": "表头之后没有可导入的学生行"})
    return output.getvalue()


def activation_excel(rows: list[dict]) -> dict | None:
    successful = [row for row in rows if row.get("activation_code")]
    if not successful:
        return None
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "学生激活码"
    sheet.append(["学生学号", "学生姓名", "专业班级", "激活码", "有效期（北京时间）"])
    for row in successful:
        expires = datetime.fromisoformat(row["activation_expires_at"]).astimezone(
            ZoneInfo("Asia/Shanghai")
        )
        sheet.append([
            row["student_number"],
            row["display_name"],
            row.get("class_name", ""),
            row["activation_code"],
            expires.replace(tzinfo=None),
        ])
        for cell in sheet[sheet.max_row][:4]:
            cell.data_type = "s"
            cell.number_format = "@"
        sheet.cell(sheet.max_row, 5).number_format = "yyyy-mm-dd hh:mm:ss"
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions
    for column, width in zip("ABCDE", (22, 18, 36, 90, 26), strict=True):
        sheet.column_dimensions[column].width = width
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="334155")
    content = io.BytesIO()
    workbook.save(content)
    return {
        "filename": "学生账号激活码.xlsx",
        "content_base64": base64.b64encode(content.getvalue()).decode("ascii"),
    }


def import_students(
    *,
    csv_payload: str,
    context: ActorContext,
    initial_password: str | None = None,
    activation_required: bool = False,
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
        if set(headers) - {"class_name"} not in (simple, legacy) or len(headers) != len(
            set(headers)
        ):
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
    if not activation_required and set(headers) in (simple, simple | {"class_name"}):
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
            "class_name": row.get("class_name", "").strip(),
        }
        try:
            with transaction.atomic():
                normalize_student_number(number)
                if not name or len(name) > 64:
                    result["error"] = "invalid_display_name"
                elif User.objects.filter(Q(student_number=number) | Q(username=number)).exists():
                    result["error"] = "duplicate_identifier"
                elif len(result["class_name"]) > 128:
                    result["error"] = "invalid_class_name"
                elif activation_required:
                    user = create_user_with_password_hash(
                        context=context,
                        username=number,
                        student_number=number,
                        email=f"{uuid4().hex}@students.invalid",
                        display_name=name,
                        password_hash=make_password(None),
                    )
                    result.update(
                        status="CREATED",
                        user_id=user.public_id,
                        **issue_student_activation(user, context, result["class_name"]),
                    )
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
