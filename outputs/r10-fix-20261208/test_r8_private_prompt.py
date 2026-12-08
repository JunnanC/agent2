"""Read the private historical input without printing or copying its contents."""
import hashlib
import json
import os
from pathlib import Path
from unittest.mock import patch

from django.test import TestCase

from apps.experiments.draft_constraints import answer_constraints, constraint_errors
from apps.experiments.tests import test_direct_experiment as fixtures
from apps.experiments.tests.test_r10_constraints import draft


class PrivateOriginalPromptTests(TestCase):
    setUp = fixtures.TestDirectExperiment.setUp
    _login = fixtures.TestDirectExperiment._login

    def test_exact_private_original(self):
        raw = Path('C:/Users/GAN45/agent2/outputs/regression-20261208-predeploy-r10/private-raw/r8-exact-original-prompt.txt').read_text(encoding='utf8')
        good = draft([[0, 1]] * 4, 'original')
        bad = draft([[0, 1]] * 3 + [[0, 1, 3]], 'original')
        rules, errors = answer_constraints(raw)
        good_errors = constraint_errors(good, raw)
        bad_errors = constraint_errors(bad, raw)
        with patch('apps.agents.lab_agent.structured_lab_response', return_value=good) as model:
            response = self.teacher.post(self.course_url + '/experiment-designs/suggest',
                {'purpose': raw, 'choice_count': 4, 'programming_count': 0},
                content_type='application/json', HTTP_IDEMPOTENCY_KEY='r10-private-original',
                **self.teacher_headers)
        data = {'input_sha256': hashlib.sha256(raw.encode()).hexdigest(),
                'input_contents': 'private historical file read only; omitted',
                'rules': repr(rules), 'parse_errors': errors,
                'good_errors': good_errors, 'bad_errors': bad_errors,
                'http_status': response.status_code, 'response': response.json(),
                'model_calls': model.call_count}
        Path(os.environ['R10_EVIDENCE_DIR'], 'exact-r8-full-prompt-after.json').write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
        # Assertions never interpolate the private input.
        assert len(errors) == 0
        assert len(good_errors) == 0
        assert len(bad_errors) > 0
        assert response.status_code == 200
        assert model.call_count == 1
        assert [q['correct_option_ids'] for q in response.json()['data']['questions']] == [['0', '1']] * 4
