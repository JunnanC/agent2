"""Parser and semantic-review edge cases, all offline."""

from unittest.mock import patch

import pytest

from apps.experiments.draft_constraints import (
    constraint_errors,
    draft_application_mode,
    requirement_errors,
    resolve_answer_constraints,
    scoped_rules_for_question,
)
from apps.experiments.draft_semantics import semantic_errors
from apps.experiments.tests.test_r12_generation import arithmetic_draft, review_for


def test_local_override_keeps_global_quantity_and_other_question_rules():
    rules, errors = resolve_answer_constraints(
        ['每题至少3个正确答案。第1题正确答案为ABC。第2题正确答案为ABD。'],
        '明确调整第2题正确答案为AC，其余各题保持不变。')
    assert not errors
    assert requirement_errors(rules, 2)  # Cannot erase the historical minimum.


def test_global_explicit_correction_replaces_scoped_historical_sets_only():
    rules, errors = resolve_answer_constraints(
        ['每题至少2个正确答案。第1题正确答案为AC。第2题改为AD。'],
        '明确更正：每题正确答案为AB。以本次更正覆盖之前要求。')
    assert not errors
    assert not constraint_errors(arithmetic_draft([[0, 1], [0, 1]]), '', rules=rules)
    assert constraint_errors(arithmetic_draft([[0, 1], [0, 3]]), '', rules=rules)
    assert any(rule.relation == 'minimum' for rule in rules)


def test_two_incompatible_current_constraints_are_not_erased_by_full_correction():
    rules, errors = resolve_answer_constraints(['每题答案为AB。'],
        '明确更正：第1题正确答案为AC。第1题正确答案为AD。以本次更正覆盖之前要求。')
    assert errors or requirement_errors(rules, 1)


@pytest.mark.parametrize(('prompt', 'mode'), [
    ('明确调整第2题正确答案为AD，其余保持不变。', 'replace'),
    ('请覆盖重生成4道题，不要追加。', 'replace'),
    ('追加4道题，重新生成完整题干、选项和解析。', 'append'),
    ('补充4道题，不要覆盖原题。', 'append'),
    ('重新生成4道题。', 'replace'),
])
def test_latest_generation_intent(prompt, mode):
    assert draft_application_mode(prompt) == mode


def test_local_update_mode_and_answer_override_keep_unrelated_question_rules():
    rules, errors = resolve_answer_constraints(
        ["生成4道多选题，每题4个选项；四题答案分别AB、AC、BD、ABC"],
        "将第2题改为AD，其余保持不变",
    )
    assert not errors
    assert constraint_errors(arithmetic_draft([[0, 1]] * 4), "", rules=rules)
    corrected = arithmetic_draft([[0, 1], [0, 3], [1, 3], [0, 1, 2]])
    assert not constraint_errors(corrected, "", rules=rules)
    assert draft_application_mode("将第2题改为AD，其余保持不变") == "replace"


def test_local_update_maps_answer_constraints_to_single_candidate_position():
    rules, errors = resolve_answer_constraints(
        ["每题至少2个正确答案。第1题正确答案为AB。第2题正确答案为AC。"],
        "将第2题改为AD，其余保持不变",
    )
    assert not errors
    projected = scoped_rules_for_question(rules, 2)
    assert not requirement_errors(projected, 1)
    candidate = arithmetic_draft([[0, 3]])
    assert not constraint_errors(candidate, "", rules=projected)


@pytest.mark.parametrize('change', ['duplicate_question', 'missing_option', 'duplicate_option',
                                  'uncertain', 'explanation_contradiction', 'wrong_semantics'])
def test_review_must_be_complete_unambiguous_and_consistent(change):
    draft = arithmetic_draft([[0, 1], [0, 2]])
    review = review_for(draft, [[0, 1], [0, 2]])
    match change:
        case 'duplicate_question':
            review.questions[1].question = 1
        case 'missing_option':
            review.questions[0].options.pop()
        case 'duplicate_option':
            review.questions[0].options[1].index = 0
        case 'uncertain':
            review.questions[0].unambiguous = False
        case 'explanation_contradiction':
            review.questions[0].explanation_consistent = False
        case 'wrong_semantics':
            review.questions[0].options[2].satisfies_question = True
    with patch('apps.experiments.draft_semantics.structured_lab_response', return_value=review):
        assert semantic_errors(draft)
