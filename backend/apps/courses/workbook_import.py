"""Read spreadsheet content without trusting producer supplied dimensions."""

import csv
import hashlib
import re
import zipfile
from contextlib import closing
from io import BytesIO, StringIO
from typing import Any

from openpyxl import load_workbook
from rest_framework.exceptions import ValidationError


def workbook_sheets(content: bytes) -> list[list[list[str]]]:
    if not content or len(content) > 10 * 1024 * 1024:
        raise ValidationError({"file": "请选择不超过 10 MB 的 Excel 文件"})
    try:
        with zipfile.ZipFile(BytesIO(content)) as archive:
            if sum(item.file_size for item in archive.infolist()) > 50 * 1024 * 1024:
                raise ValueError("expanded workbook too large")
        with closing(load_workbook(BytesIO(content), read_only=True, data_only=True)) as workbook:
            result = []
            for sheet in workbook:
                sheet.reset_dimensions()
                rows = []
                for index, row in enumerate(sheet.iter_rows(values_only=True)):
                    if index >= 5000 or len(row) > 50:
                        raise ValueError("too many rows or columns")
                    rows.append(["" if value is None else str(value).strip() for value in row])
                result.append(rows)
            return result
    except (ValueError, OSError, KeyError, zipfile.BadZipFile) as exc:
        raise ValidationError({"file": "无法读取 Excel 文件，请检查格式或内容大小"}) from exc


def roster_csv(content: bytes) -> str:
    aliases = {
        "学号": "student_number",
        "学生学号": "student_number",
        "姓名": "display_name",
        "邮箱": "email",
        "用户名": "username",
    }
    for rows in workbook_sheets(content):
        for index, row in enumerate(rows[:20]):
            headers = [aliases.get(value, value) for value in row]
            if not set(headers) & {"student_number", "email", "username"}:
                continue
            output = StringIO()
            writer = csv.writer(output)
            writer.writerow(headers)
            writer.writerows(row for row in rows[index + 1 :] if any(row))
            return output.getvalue()
    raise ValidationError({
        "file": "未找到学号列。请上传学生名单，需包含“学号”或 student_number 列；"
        "课表不能作为名单导入。"
    })


def matrix_timetable(
    sheets: list[list[list[str]]],
) -> tuple[list[str], list[dict[str, Any]]] | None:
    # A task list disambiguates teaching slots from office hours and supervision.
    course_titles = set()
    for sheet in sheets:
        for position, row in enumerate(sheet[:20]):
            if "课程名称" in row and "授课班级" in row:
                column = row.index("课程名称")
                course_titles.update(
                    values[column]
                    for values in sheet[position + 1 :]
                    if len(values) > column and values[column]
                )
    headers = [
        "教务教学班编号",
        "课程名称",
        "星期",
        "开始节次",
        "结束节次",
        "开始周",
        "结束周",
        "教室",
        "教师",
    ]
    for rows in sheets:
        for index, row in enumerate(rows[:20]):
            days = {
                col: value
                for col, value in enumerate(row)
                if re.fullmatch(r"星期[一二三四五六日天]", value)
            }
            if not days:
                continue
            result = []
            for row_no, values in enumerate(rows[index + 1 :], index + 2):
                period = re.search(r"第?(\d+)\s*[-—–至~～]\s*(\d+)节", values[0] if values else "")
                if not period:
                    continue
                for col, day in days.items():
                    lines = values[col].splitlines() if col < len(values) else []
                    if len(lines) < 2 or "·" not in lines[1]:
                        continue
                    title = lines[0].strip()
                    if course_titles:
                        canonical = next((name for name in course_titles if title == name), None)
                        if canonical is None:
                            canonical = next(
                                (
                                    name
                                    for name in course_titles
                                    if title in {name + "（上机）", name + "(上机)"}
                                ),
                                None,
                            )
                        if canonical is None:
                            continue
                        title = canonical
                    group, room = lines[1].rsplit("·", 1)
                    code = (
                        "GRID-"
                        + hashlib.sha256(f"{title}|{group.strip()}".encode())
                        .hexdigest()[:16]
                        .upper()
                    )
                    cells = [code, title, day, period[1], period[2], "", "", room.strip(), ""]
                    result.append({
                        "row_no": row_no,
                        "cells": dict(zip(headers, cells, strict=True)),
                    })
            if result:
                return headers, result
    return None
