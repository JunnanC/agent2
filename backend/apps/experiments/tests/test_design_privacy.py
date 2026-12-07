from copy import deepcopy

import pytest

from apps.core.errors import StateConflict
from apps.experiments.design_privacy import validate_student_text


def design() -> dict:
    return {
        "guidance": "公开输入 1 2，输出 3。求两个整数之和。",
        "questions": [{
            "task_type": "PROGRAMMING", "title": "求和", "description": "读取两个整数。",
            "explanation": "相加即可。", "starter_code": "a, b = map(int, input().split())",
            "samples": [{"input": "1 2", "output": "3"}],
            "hidden_cases": [{"input": "-1 4", "output": "3"}],
        }],
    }


@pytest.mark.parametrize("field", ["guidance", "title", "report_requirements"])
def test_private_fixture_cannot_be_written_in_shared_student_text(field: str) -> None:
    data = design()
    data[field] = "隐藏用例输入：-1\t４，输出：3"
    with pytest.raises(StateConflict) as error:
        validate_student_text(data)
    assert error.value.detail["student_content"] == "hidden_case_leak"
    assert error.value.detail["field"] == field
    assert "-1" not in str(error.value.detail)


@pytest.mark.parametrize("field", [
    "title", "description", "explanation", "instructions", "starter_code", "options",
])
def test_private_fixtures_are_checked_across_questions(field: str) -> None:
    data = design()
    data["questions"].append({"task_type": "SINGLE_CHOICE", field: ["输入 -1 4"]})
    with pytest.raises(StateConflict):
        validate_student_text(data)


def test_public_samples_and_common_outputs_are_preserved_without_mutation() -> None:
    data = design()
    original = deepcopy(data)
    validate_student_text(data)
    assert data == original


def test_complete_private_values_do_not_match_parts_of_other_numbers() -> None:
    data = design()
    data["guidance"] = "公开示例 1 2 → 3；另一个输入为 -1 40。"
    validate_student_text(data)


def test_private_output_is_checked_even_when_input_is_absent() -> None:
    data = design()
    data["questions"][0]["hidden_cases"][0]["output"] = "secret-output"
    data["guidance"] = "测试答案为 secret-output。"
    with pytest.raises(StateConflict):
        validate_student_text(data)


def test_scalar_fixture_values_do_not_block_normal_prose_or_starter_code() -> None:
    data = design()
    data["questions"][0]["hidden_cases"] = [{"input": "0", "output": "1"}]
    data["guidance"] = "题目1：输入范围从 0 到 100，公开样例输出 3。"
    data["questions"][0]["starter_code"] = "answer = 0\nprint(answer)"
    validate_student_text(data)
    data["guidance"] = "隐藏用例输入 0，输出 1。"
    with pytest.raises(StateConflict):
        validate_student_text(data)
