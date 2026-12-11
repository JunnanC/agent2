"""R12 actual-input replay with an isolated DB and controlled model candidates."""

import json
import os
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from apps.agents.lab_agent import LabDraft
from apps.experiments.draft_semantics import SemanticReview, explanation_claims
from apps.experiments.tests import test_direct_experiment as fixtures

SAMPLES = json.loads((Path(__file__).parent / 'fixtures/r12_choices.json').read_text('utf8'))
G1, G9, G10, G12 = SAMPLES


def candidate(sample):
    return LabDraft.model_validate({
        'guidance': '逐项分析并记录过程。', 'report_requirements': '',
        'questions': [{**{k: q[k] for k in ('task_type', 'title', 'description', 'explanation')},
                       'options': [o['text'] for o in q['options']],
                       'correct_indices': [int(i) for i in q['correct_option_ids']]}
                      for q in sample['questions']],
    })


def arithmetic_draft(answers):
    """Complete new stems/options/explanations, not a patched answer field."""
    return LabDraft.model_validate({
        'guidance': '逐项计算并记录推导。', 'report_requirements': '',
        'questions': [{
            'task_type': 'MULTIPLE_CHOICE', 'title': f'整数等式-{i}',
            'description': '在通常的整数算术中，选择所有成立的等式。',
            'options': [f'{n}+1={n + (1 if n in correct else 2)}' for n in range(4)],
            'correct_indices': correct,
            'explanation': '逐项计算左侧与右侧比较；成立的选项为'
                           + '、'.join(chr(65 + n) for n in correct) + '，其余等式不成立。',
        } for i, correct in enumerate(answers, 1)],
    })


def review_for(draft, truths, *, consistent=True):
    return SemanticReview.model_validate({'questions': [
        {'question': i, 'unambiguous': True, 'explanation_consistent': consistent,
         'explanation_claims': [{'index': n, 'supported': consistent, 'reason': '受控逐句核对'}
                                for n, _ in enumerate(explanation_claims(q.explanation))],
         'reason': '独立受控语义判定', 'options': [
             {'index': n, 'satisfies_question': n in correct,
              'reason': '根据题干逐项核对的受控判定'} for n in range(len(q.options))]}
        for i, (q, correct) in enumerate(zip(draft.questions, truths, strict=True), 1)
    ]})


def regenerated_bad(draft):
    result = draft.model_copy(deep=True)
    for q in result.questions:
        q.description += '请逐项判断。'
        q.options = [text + '（本次重新表述）' for text in q.options]
        q.explanation += '请核对各项。'
    return result


class R12GenerationTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login

    def post(self, prompt, candidates, history=(), reviews=()):
        with (
            patch('apps.agents.lab_agent.structured_lab_response', side_effect=candidates) as model,
            patch('apps.experiments.draft_semantics.structured_lab_response',
                  side_effect=reviews) as reviewer,
        ):
            response = self.teacher.post(self.course_url + '/experiment-designs/suggest', {
                'purpose': prompt, 'history': list(history),
                'choice_count': 4, 'programming_count': 0,
            }, content_type='application/json', HTTP_IDEMPOTENCY_KEY='r12-replay',
                **self.teacher_headers)
        if directory := os.environ.get('R12_EVIDENCE_DIR'):
            Path(directory).mkdir(parents=True, exist_ok=True)
            Path(directory, self._testMethodName + '.json').write_text(json.dumps({
                'boundary': 'isolated SQLite; controlled model; no real AI or network',
                'prompt': prompt, 'history': history,
                'status': response.status_code, 'response': response.json(),
                'model_calls': model.call_count,
                'candidates': [c.model_dump(mode='json') for c in candidates],
                'review_calls': reviewer.call_count,
                'reviews': [r.model_dump(mode='json') for r in reviews],
            }, ensure_ascii=False, indent=2), encoding='utf8')
        self.last_reviewer = reviewer
        return response, model

    def test_g1_semantically_inconsistent_candidate_is_not_returned(self):
        bad = candidate(G1)
        review = review_for(bad, [[0, 1], [0, 1], [0, 1, 2], [0, 1]], consistent=False)
        response, model = self.post(G1['prompt'], [bad, regenerated_bad(bad)],
                                    reviews=[review, review])
        assert response.status_code == 409, response.content
        assert model.call_count == self.last_reviewer.call_count == 2

    def test_g12_semantically_inconsistent_candidate_is_not_returned(self):
        bad = candidate(G12)
        review = review_for(bad, [[0, 1], [0, 2], [0, 1, 3], [0, 1]], consistent=False)
        response, _ = self.post(G12['prompt'], [bad, regenerated_bad(bad)],
                                history=[G9['prompt']], reviews=[review, review])
        assert response.status_code == 409, response.content

    def test_g10_local_adjustment_preserves_other_question_requirements(self):
        truths = [[0, 1], [0, 3], [1, 3], [0, 1, 2]]
        good = arithmetic_draft(truths)
        response, _ = self.post(G10['prompt'], [good], history=[G9['prompt']],
                                reviews=[review_for(good, truths)])
        assert response.status_code == 200, response.content
        assert [q['correct_option_ids'] for q in response.json()['data']['questions']] == [
            ['0', '1'], ['0', '3'], ['1', '3'], ['0', '1', '2']]

    def test_g1_rejection_regenerates_every_field_and_blindly_reviews_again(self):
        bad, truths = candidate(G1), [[0, 1]] * 4
        good = arithmetic_draft(truths)
        response, model = self.post(G1['prompt'], [bad, good], reviews=[
            review_for(bad, [[0, 1], [0, 1], [0, 1, 2], [0, 1]], consistent=False),
            review_for(good, truths),
        ])
        assert response.status_code == 200, response.content
        assert model.call_count == self.last_reviewer.call_count == 2
        for actual, expected in zip(response.json()['data']['questions'],
                                    good.questions, strict=True):
            assert actual['description'] == expected.description
            assert actual['title'] == expected.title
            assert actual['explanation'] == expected.explanation
            assert [o['text'] for o in actual['options']] == expected.options
        review_input = self.last_reviewer.call_args.kwargs['data']
        assert 'correct_indices' not in json.dumps(review_input)
        assert 'purpose' not in review_input

    def test_g12_success_returns_replace_and_regenerates_semantics(self):
        truths = [[0, 1], [0, 3], [1, 3], [0, 1, 2]]
        bad, good = candidate(G12), arithmetic_draft(truths)
        response, _ = self.post(G12['prompt'], [bad, good], history=[G9['prompt']], reviews=[
            review_for(bad, [[0, 1], [0, 2], [0, 1, 3], [0, 1]], consistent=False),
            review_for(good, truths),
        ])
        assert response.status_code == 200, response.content
        assert response.json()['data']['application_mode'] == 'replace'
        assert 'target_index' not in response.json()['data']

    def test_explicit_append_returns_append_and_keeps_requested_count(self):
        truths = [[0, 1], [0, 3], [1, 3], [0, 1, 2]]
        good = arithmetic_draft(truths)
        response, _ = self.post(
            '明确追加4道完整多选题，每题4个选项；保留完整答案和解析。',
            [good], history=[], reviews=[review_for(good, truths)],
        )
        assert response.status_code == 200, response.content
        assert response.json()['data']['application_mode'] == 'append'
        assert 'target_index' not in response.json()['data']
        assert len(response.json()['data']['questions']) == 4

    def test_real_conflict_does_not_call_either_model(self):
        response, model = self.post('第1题恰好2个正确答案，同时第1题至少3个正确答案。', [])
        assert response.status_code == 409
        assert model.call_count == self.last_reviewer.call_count == 0

    def test_reviewer_unavailable_fails_closed(self):
        good = arithmetic_draft([[0, 1]] * 4)
        response, _ = self.post(G1['prompt'], [good], reviews=[])
        assert response.status_code == 409
        assert '保留当前内容' in response.json()['error']['detail']['hint']

    def test_answer_only_patch_is_not_accepted_as_complete_regeneration(self):
        bad = candidate(G1)
        patched = bad.model_copy(deep=True)
        patched.questions[2].correct_indices = [0, 1, 2]
        response, model = self.post(G1['prompt'], [bad, patched], reviews=[
            review_for(bad, [[0, 1], [0, 1], [0, 1, 2], [0, 1]], consistent=False),
        ])
        assert response.status_code == 409
        assert model.call_count == 2 and self.last_reviewer.call_count == 1
        assert '未完整重新设计' in response.json()['error']['detail']['hint']
