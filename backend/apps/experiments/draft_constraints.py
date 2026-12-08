"""Validate explicit teacher answer constraints without changing option semantics."""

import re
from typing import Any


def answer_constraint(purpose: str) -> tuple[set[int] | None, int | None]:
    match = re.search(
        r'(?:正确答案|正确选项|答案集合)\s*(?:均|都)?\s*(?:只能|仅|只)?\s*(?:为|是|选|=|：|:)\s*'
        r'([A-F](?:\s*[,，、和及+]?\s*[A-F])*)', purpose, re.I,
    )
    indices = {ord(letter.upper()) - ord('A') for letter in re.findall(r'[A-F]', match[1], re.I)} \
        if match else None
    count = re.search(r'(?:恰好|仅有|只有|正好)\s*([1-6一二两三四五六])\s*个?\s*正确(?:选项|答案)',
                      purpose)
    number = None
    if count:
        number = int(count[1]) if count[1].isdigit() else {
            '一': 1, '二': 2, '两': 2, '三': 3, '四': 4, '五': 5, '六': 6,
        }[count[1]]
    return indices, number


def constraint_errors(draft: Any, purpose: str) -> list[str]:
    indices, count = answer_constraint(purpose)
    errors = []
    for index, question in enumerate(draft.questions, 1):
        actual = set(question.correct_indices)
        if indices is not None and actual != indices or count is not None and len(actual) != count:
            errors.append(f'第{index}题不符合教师明确的正确选项集合/数量约束。')
    return errors
