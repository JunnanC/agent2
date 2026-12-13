from base64 import b64encode
from io import BytesIO
from math import ceil
from unicodedata import east_asian_width

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter


def _append(sheet, values, *, header=False):
    sheet.append(list(values))
    for cell in sheet[sheet.max_row]:
        cell.font = Font(name="Arial", size=11, bold=header, color="FFFFFF" if header else "172033")
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        if isinstance(cell.value, str):
            # Keep identifiers and formula-like names as literal Excel text.
            cell.data_type = "s"
            cell.number_format = "@"
        elif isinstance(cell.value, float):
            cell.number_format = "0.00"
        if header:
            cell.fill = PatternFill("solid", fgColor="334155")
    sheet.row_dimensions[sheet.max_row].height = 30 if header else 28


def _table(sheet, headers, rows, *, primary=False):
    _append(sheet, headers, header=True)
    header_row = sheet.max_row
    for values in rows:
        _append(sheet, values)
    if primary:
        sheet.freeze_panes = f"A{header_row + 1}"


def grade_workbook(*, course, report, student_numbers):
    workbook = Workbook()
    summary_sheet = workbook.active
    summary_sheet.title = "成绩汇总"
    course_sheet = workbook.create_sheet("课程实验")
    details_sheet = workbook.create_sheet("学生实验明细")
    summary = report["summary"]
    _table(
        summary_sheet,
        ["完成度(%)", "挂科率(%)", "班级累计得分", "班级累计满分", "待确认记录数"],
        [
            [
                summary["completion_rate"],
                summary["failure_rate"],
                summary["score"],
                summary["max_score"],
                len(report["awaiting_confirmation"]),
            ]
        ],
    )
    summary_sheet.append([])
    students = sorted(
        report["students"], key=lambda student: (-student["score"], student["student_id"])
    )
    ranks = {}
    previous_score = None
    rank = 0
    for index, student in enumerate(students, 1):
        if student["score"] != previous_score:
            rank = index
            previous_score = student["score"]
        ranks[student["student_id"]] = rank
    _table(
        summary_sheet,
        ["学生ID", "学号", "学生姓名", "排名", "学生总分", "总满分", "完成度(%)"],
        (
            [
                student["student_id"],
                student_numbers.get(student["student_id"]),
                student["student_name"],
                ranks[student["student_id"]],
                student["score"],
                student["max_score"],
                student["completion_rate"],
            ]
            for student in students
        ),
        primary=True,
    )
    summary_sheet.append([])
    _table(
        summary_sheet,
        ["分项", "得分率(%)", "教学建议"],
        ([part["label"], part["percent"], part["suggestion"]] for part in report["parts"]),
    )
    if report["awaiting_confirmation"]:
        summary_sheet.append([])
        reasons = {
            "ENROLLMENT_UNCONFIRMED": "班级或入班记录待核对",
            "RELEASED_PARTS_UNCONFIRMED": "分项成绩待核对",
        }
        _table(
            summary_sheet,
            ["待确认任务ID", "原因"],
            (
                [row["task_id"], reasons.get(row["reason"], row["reason"])]
                for row in report["awaiting_confirmation"]
            ),
        )
    _table(
        course_sheet,
        ["课程ID", "课程名称", "课程代码"],
        [[course.public_id, course.title, course.code]],
    )
    course_sheet.append([])
    _table(
        course_sheet,
        ["实验ID", "实验名称", "应做人数", "完成人数", "得分率(%)"],
        (
            [
                experiment[key]
                for key in ("publication_id", "title", "expected", "completed", "percent")
            ]
            for experiment in report["experiments"]
        ),
        primary=True,
    )
    titles = {
        experiment["publication_id"]: experiment["title"] for experiment in report["experiments"]
    }
    statuses = {"NOT_SUBMITTED": "未提交", "PARTIAL": "部分提交", "SUBMITTED": "已完成"}
    _table(
        details_sheet,
        ["实验ID", "实验名称", "学生ID", "学号", "学生姓名", "提交状态", "实得分", "满分"],
        (
            [
                row["publication_id"],
                titles[row["publication_id"]],
                row["student_id"],
                student_numbers.get(row["student_id"]),
                row["student_name"],
                statuses[row["status"]],
                row["score"],
                row["max_score"],
            ]
            for row in report["results"]
        ),
        primary=True,
    )
    widths = (
        (32, 26, 38, 18, 20, 16, 18),
        (32, 38, 28, 16, 16),
        (32, 38, 32, 26, 22, 16, 16, 16),
    )
    for sheet, column_widths in zip(workbook.worksheets, widths, strict=True):
        sheet.sheet_view.showGridLines = False
        for index, width in enumerate(column_widths, 1):
            sheet.column_dimensions[get_column_letter(index)].width = width
        for row in sheet:
            lines = max(
                sum(
                    max(
                        1,
                        ceil(
                            sum(2 if east_asian_width(c) in "WF" else 1 for c in line)
                            / (column_widths[cell.column - 1] - 2)
                        ),
                    )
                    for line in (str(cell.value or "").splitlines() or [""])
                )
                for cell in row
            )
            dimension = sheet.row_dimensions[row[0].row]
            dimension.height = max(dimension.height or 28, lines * 16 + 10)
    output = BytesIO()
    workbook.save(output)
    return {
        "filename": f"class-{course.public_id}-grades.xlsx",
        "content_base64": b64encode(output.getvalue()).decode("ascii"),
    }
