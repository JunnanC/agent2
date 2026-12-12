"""Bounded regeneration of whole failed questions, preserving every valid item."""

import re
from typing import Any

from apps.agents.lab_agent import DraftChoice, LabDraft, structured_lab_response

from .draft_semantics import SORTING_FACTS


def regenerate_failed_questions(
    draft: LabDraft, failures: list[str], data: dict[str, Any],
) -> LabDraft | None:
    failed = sorted({int(match[1]) for failure in failures
                     for match in re.finditer(r'第(\d+)题', failure)})
    if not failed or len(failed) > 4 or any(i > len(draft.questions) for i in failed):
        return None
    result = draft.model_copy(deep=True)
    contract = data['generation_contract']
    for number in failed:
        old = draft.questions[number - 1]
        question = structured_lab_response(
            DraftChoice,
            system=(
                '只设计一道全新的完整选择题，包含题干、全部选项、完整正确集合和逐项解析。'
                '这是独立重建，不要尝试解释或保留旧题的错误选项。'
                '先构造事实正确与错误的陈述，再按给定下标排列；不准用教师标准把真命题说成假。'
                '解析只描述最终选项，不写修正过程。correct_indices是零起始下标。'
                + SORTING_FACTS
            ),
            data={
                'purpose': data['purpose'], 'topic': old.title, 'question_number': number,
                'task_type': contract.get('task_type') or old.task_type,
                'option_count': contract.get('option_count') or len(old.options),
                'answer_contract': [row for row in contract.get('choice_questions', [])
                                    if row['question'] == number],
                'answer_rules': [row for row in contract.get('answer_rules', [])
                                 if row['questions'] == 'all' or number in row['questions']],
                'validation_failures': [s for s in failures if f'第{number}题' in s],
            },
        )
        question = DraftChoice.model_validate(question)
        if (question.description == old.description or question.options == old.options
                or question.explanation == old.explanation):
            return None
        result.questions[number - 1] = question
    return result
