"""Whole-question reconstruction keeps valid questions and never patches a key."""

from unittest.mock import patch

from apps.experiments.draft_regeneration import regenerate_failed_questions

from .test_r12_generation import arithmetic_draft


def test_only_failed_question_is_wholly_rebuilt_then_revalidated_by_caller() -> None:
    old = arithmetic_draft([[0, 1], [0, 2]])
    replacement = arithmetic_draft([[0, 3]]).questions[0]
    replacement.description = '在整数算术中，选出成立的等式；请核对每个算式。'
    contract = {'task_type': 'MULTIPLE_CHOICE', 'option_count': 4,
                'choice_questions': [{'question': 2, 'required_correct_indices': [0, 3]}]}
    with patch('apps.experiments.draft_regeneration.structured_lab_response',
               return_value=replacement) as model:
        result = regenerate_failed_questions(old, ['第2题选项语义不一致'],
                    {'purpose': '新建完整题目', 'generation_contract': contract})
    assert result is not None
    assert result.questions[0] == old.questions[0]
    assert result.questions[1] == replacement
    assert old.questions[1] != replacement
    assert 'previous_draft' not in model.call_args.kwargs['data']


def test_unchanged_candidate_is_not_accepted_as_whole_question_rebuild() -> None:
    old = arithmetic_draft([[0, 1]])
    with patch('apps.experiments.draft_regeneration.structured_lab_response',
               return_value=old.questions[0]):
        result = regenerate_failed_questions(old, ['第1题选项语义不一致'],
                    {'purpose': '新建完整题目', 'generation_contract': {}})
    assert result is None
