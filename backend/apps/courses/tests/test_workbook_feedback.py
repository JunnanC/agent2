from io import BytesIO
from zipfile import ZipFile

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from openpyxl import Workbook
from rest_framework.exceptions import ValidationError

from apps.courses.serializers import CourseCreateSerializer
from apps.courses.workbook_import import matrix_timetable, roster_csv, workbook_sheets
from apps.experiments.source_documents import question_source


def workbook_bytes(rows):
    book = Workbook()
    for row in rows:
        book.active.append(row)
    output = BytesIO()
    book.save(output)
    return output.getvalue()


def test_roster_accepts_chinese_headers_and_preserves_leading_zero():
    data = workbook_bytes([
        ["学生名单"],
        ["学号", "姓名", "专业班级"],
        ["001234", "李明", "软件一班"],
    ])
    result = roster_csv(data)
    assert "student_number,display_name,专业班级" in result
    assert "001234,李明,软件一班" in result


def test_workbook_with_incorrect_dimensions_still_reads_all_rows():
    import re

    original = workbook_bytes([["学号", "姓名"], ["001", "学生"]])
    output = BytesIO()
    with ZipFile(BytesIO(original)) as source, ZipFile(output, "w") as target:
        for item in source.infolist():
            data = source.read(item)
            if item.filename == "xl/worksheets/sheet1.xml":
                data = re.sub(rb'<dimension ref="[^"]+"', b'<dimension ref="A1"', data)
            target.writestr(item, data)
    assert "001,学生" in roster_csv(output.getvalue())


def test_timetable_is_not_a_student_roster():
    data = workbook_bytes([
        ["教师课表"],
        ["节次", "时间", "星期一"],
        ["第1—2节", "08:00", "Python\n软件一班 · 教1-302"],
    ])
    with pytest.raises(ValidationError, match="学号"):
        roster_csv(data)
    headers, rows = matrix_timetable(workbook_sheets(data))
    assert "教务教学班编号" in headers
    assert rows[0]["cells"]["课程名称"] == "Python"
    assert rows[0]["cells"]["开始节次"] == "1"
    assert rows[0]["cells"]["结束节次"] == "2"
    assert rows[0]["cells"]["教室"] == "教1-302"


def test_course_schedule_validates_ranges():
    base = {
        "title": "数据结构",
        "visibility": "UNLISTED",
        "schedules": [{"weekday": 3, "start_period": 4, "end_period": 2}],
    }
    serializer = CourseCreateSerializer(data=base)
    assert not serializer.is_valid()
    base["schedules"][0]["end_period"] = 5
    serializer = CourseCreateSerializer(data=base)
    assert serializer.is_valid(), serializer.errors


def test_question_source_reads_utf8_and_rejects_binary_formats():
    uploaded = SimpleUploadedFile("questions.txt", "排序题\n请解释稳定性".encode())
    assert "稳定性" in question_source(uploaded)
    with pytest.raises(ValidationError):
        question_source(SimpleUploadedFile("questions.xlsx", b"binary"))


def test_question_source_extracts_word_paragraphs():
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>第一题</w:t></w:r></w:p>'
            '<w:p><w:r><w:t>解释稳定排序</w:t></w:r></w:p></w:body></w:document>',
        )
    text = question_source(SimpleUploadedFile("questions.docx", output.getvalue()))
    assert text == "第一题\n解释稳定排序"
