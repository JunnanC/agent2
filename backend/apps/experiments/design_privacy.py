"""Keep private fixtures out of student-facing experiment prose."""

import re
import unicodedata
from typing import Any

from apps.core.errors import StateConflict


def _text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).split())


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [text for item in value.values() for text in _strings(item)]
    if isinstance(value, list):
        return [text for item in value for text in _strings(item)]
    return []


def validate_student_text(design: dict[str, Any]) -> None:
    questions = design.get("questions", [])
    if any(question.get("task_type") in {"SINGLE_CHOICE", "MULTIPLE_CHOICE"}
           for question in questions):
        validate_public_answers(design)
    public_values = {
        _text(value)
        for question in questions
        for case in question.get("samples", [])
        for value in (case["input"], case["output"])
    }
    private_values = {
        _text(value)
        for question in questions
        for case in question.get("hidden_cases", [])
        for value in (case["input"], case["output"])
        if _text(value) and _text(value) not in public_values
    }
    if not private_values:
        return
    # A scalar such as 0 or 1 is common in prose and starter code. It does not
    # identify a private fixture by itself; require an explicit private-case label.
    scalar = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
    private_labels = re.compile(
        r"隐藏(?:测试)?(?:用例|输入|输出|答案)|"
        r"hidden[ _-]*(?:test[ _-]*)?(?:case|input|output|answer)",
        re.IGNORECASE,
    )
    fields = {
        key: design.get(key, "")
        for key in ("title", "description", "guidance", "report_requirements")
    }
    for index, question in enumerate(questions):
        fields.update({
            f"questions.{index}.{key}": question.get(key, "")
            for key in (
                "title", "description", "instructions", "explanation", "options", "starter_code",
            )
        })
    patterns = [
        (re.compile(r"(?<![A-Za-z0-9_.+-])" + re.escape(value) + r"(?![A-Za-z0-9_.])"),
         bool(scalar.fullmatch(value)))
        for value in private_values
    ]
    for field, value in fields.items():
        if any(
            pattern.search(_text(text)) and (not numeric or private_labels.search(_text(text)))
            for text in _strings(value)
            for pattern, numeric in patterns
        ):
            # Do not echo private fixture values into validation responses or logs.
            raise StateConflict(detail={
                "student_content": "hidden_case_leak",
                "field": field,
                "hint": "学生可见内容包含隐藏用例数据，请将其移至隐藏用例字段后重试。",
            })


def validate_public_answers(design: dict[str, Any]) -> None:
    """Catch explicit answer-key declarations, without inspecting private explanations."""
    declaration = re.compile(
        r"(?:正确\s*(?:答案|选项)|参考答案|标准答案|答案)\s*"
        r"(?:均|都|全部|分别)?\s*(?:为|是|[:：=])\s*[*_`\s]*"
        r"(?:[A-F](?![A-Za-z])|[（(\[【]?\s*[A-F][）)\]】]|选项\s*[A-F]|第\s*[一二三四五六1-6]\s*项)|"
        r"(?:correct\s+(?:answers?|options?)|answer\s*key)\s*"
        r"(?:(?:are|is)\s*|[:=]\s*)[*_`\s]*[A-F](?![A-Za-z])",
        re.IGNORECASE,
    )
    fields = {key: design.get(key, "") for key in (
        "title", "description", "guidance", "report_requirements",
    )}
    for index, question in enumerate(design.get("questions", [])):
        fields.update({f"questions.{index}.{key}": question.get(key, "") for key in (
            "title", "description", "instructions", "options",
        )})
    for field, value in fields.items():
        if any(declaration.search(_text(text)) for text in _strings(value)):
            raise StateConflict(detail={
                "student_content": "choice_answer_leak", "field": field,
                "hint": "学生可见内容包含选择题答案，请将答案移至正确选项或私有解析字段后重试。",
            })
