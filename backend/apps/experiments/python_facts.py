"""Small executable Python oracles supplement, never replace, semantic review.

Only recognized assertions are checked. No generated code is ever executed:
integer literal conversion is parsed with ast.literal_eval and bounded builtins.
"""

import ast
import re
from typing import Any


def reverse_witness() -> dict[str, Any]:
    rows = [('first', 1), ('second', 1), ('third', 0)]
    return {'input': rows, 'descending': sorted(rows, key=lambda row: row[1], reverse=True),
            'reversed_ascending': list(reversed(sorted(rows, key=lambda row: row[1])))}


def reverses_equal_keys(text: str) -> bool:
    """Recognize a positive claim that contradicts the duplicate-key witness."""
    for sentence in re.split(r'[。；\n]', text):
        if not re.search(r'reverse\s*=\s*True', sentence, re.I):
            continue
        claim = re.search(
            r'(?:相等|等键|同键)[^。；]{0,35}(?:次序|顺序)[^。；]{0,12}(?:反转|颠倒)'
            r'|(?:最终|排序)(?:结果|序列)[^。；]{0,8}(?:整体|直接)反转', sentence,
        )
        if claim and not re.search(
            r'不会|不能|并非|不是|不等于|不正确|不成立|错误|误解|不应', sentence,
        ):
            witness = reverse_witness()
            return witness['descending'] != witness['reversed_ascending']
    return False


def literal_int_assertion(text: str) -> bool | None:
    match = re.fullmatch(
        r"\s*(?:表达式\s*)?int\(\s*('[^'\n]{1,80}'|\"[^\"\n]{1,80}\")\s*,\s*"
        r'(\d{1,2})\s*\)\s*(?:可以正常返回|(?:的结果)?(?:是|为)|返回|==|=)\s*(-?\d{1,30})[。.]?\s*',
        text,
    )
    if not match:
        return None
    try:
        return int(ast.literal_eval(match[1]), int(match[2])) == int(match[3])
    except ValueError:
        return False


def python_fact_errors(draft: Any) -> list[str]:
    errors = []
    if reverses_equal_keys(draft.guidance):
        errors.append('实验指导的reverse=True行为与稳定降序的可执行反例不一致。')
    for number, question in enumerate(draft.questions, 1):
        python = 'python' in (draft.guidance + question.title + question.description).lower()
        if not python:
            continue
        negative = bool(re.search(r'哪些[^？?]*(?:错误|不正确|不成立)|选出[^？?]*错误',
                                  question.description))
        for index, option in enumerate(question.options):
            truth = literal_int_assertion(option)
            if reverses_equal_keys(option):
                truth = False
            if truth is not None and (index in question.correct_indices) != (truth != negative):
                errors.append(f'第{number}题完整答案集合与Python独立执行事实不一致。')
        if reverses_equal_keys(question.explanation):
            errors.append(f'第{number}题解析的reverse=True行为与稳定性执行反例不一致。')
        if re.search(r'int\(\)|int\(', question.explanation) and re.search(
            r"(?:指定\s*base|指定进制)[^。；]{0,25}(?:不能|不允许)带[^。；]{0,8}0b"
            r"|(?:带|包含)[^。；]{0,8}0b[^。；]{0,20}(?:抛出|引发|产生)\s*ValueError",
            question.explanation,
        ) and int('0b101', 2) == 5:
            errors.append(f'第{number}题解析错误否认了匹配进制前缀的合法整数转换。')
    return errors
