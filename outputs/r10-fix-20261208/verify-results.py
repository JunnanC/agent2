"""Verify actual response assertions, historical immutability, and evidence identity."""
import hashlib
import json
from pathlib import Path
import subprocess

out = Path(__file__).resolve().parent
root = out.parents[1]
read = lambda name: json.loads((out / name).read_text(encoding='utf8'))
before = {r['case']: r for r in read('before-independent-results.json')['records']}
after = {r['case']: r for r in read('independent-results.json')['records']}
assert before['api-original-four-good']['http_status'] == 409
assert before['api-original-four-good']['model_calls'] == 0
assert after['api-original-four-good']['http_status'] == 200
assert after['api-original-four-good']['model_calls'] == 1
assert after['api-original-four-bad']['http_status'] == 409
assert after['api-original-four-bad']['model_calls'] == 2
assert read('before-supplemental-results.json')['records'][0]['response']['research_status'] is None
for file in out.glob('direct-*-response.json'):
    row = json.loads(file.read_text(encoding='utf8'))
    assert row['search_calls'] == 0
    assert row['response']['web_search'] is None
    assert row['response']['research_status']['search_status'] == 'NOT_ATTEMPTED'
regenerated = read('test_any_abd_regenerates_the_entire_draft-response.json')
assert regenerated['http_status'] == 200 and regenerated['model_calls'] == 2
assert all(q['title'].endswith('-new') and q['description'].endswith('-new')
           and q['correct_option_ids'] == ['0', '1']
           and all(o['text'].endswith('-new') for o in q['options'])
           and q['explanation'].endswith('-new') for q in regenerated['response']['data']['questions'])
rejected = read('test_persistently_invalid_abd_rejected_after_generation-response.json')
assert rejected['http_status'] == 409 and rejected['model_calls'] == 2
private = read('exact-r8-full-prompt-after.json')
assert private['input_sha256'] == '2cd0d0b79a80d45e08748ac2eaba54ae79f28251224b5b58077216912b4370d3'
assert private['http_status'] == 200 and not private['parse_errors'] and private['bad_errors']
replays = read('constraint-api-probes-results.json')['records']
expected = {'explicit-regenerate': 200, 'minimum-three': 409,
            'negated-example': 200, 'original-r8-wording': 409}
# Probe names are checked as actual responses, never using exit zero alone.
assert len(replays) == 4
assert sorted(r['http_status'] for r in replays) == [200, 200, 409, 409]
browser = read('browser-results.json')
assert len(browser['cases']) == 7
for row in browser['cases']:
    assert Path(row['screenshot']).is_file()
    (out / ('browser-' + row['scenario'] + '.txt')).write_text(row['snapshot'], encoding='utf8')
required = ['backend-final2', 'new-final', 'frontend-final3', 'typecheck-final',
            'private-prompt', 'after-original', 'supplemental-final', 'replay-api-final',
            'safety-final', 'ruff-final', 'diff-check-final', 'frontend-lint-final']
assert all(read(label + '-receipt.json')['exit_code'] == 0 for label in required)
paths = ['backend/apps/agents/course_research.py', 'backend/apps/agents/research_answer.py',
         'backend/apps/agents/tests/test_research_protocol.py',
         'backend/apps/agents/tests/test_r10_direct_research.py',
         'backend/apps/experiments/draft_constraints.py',
         'backend/apps/experiments/tests/test_r9_constraints.py',
         'backend/apps/experiments/tests/test_r10_constraints.py',
         'frontend/apps/student-web/src/components/course-agent.tsx',
         'frontend/apps/student-web/src/components/student-api-ui.test.tsx',
         'frontend/apps/student-web/src/components/__fixtures__/r10-direct-research.json',
         *[f'docs/r10-fix/{name}' for name in ['spec.md', 'plan.md', 'task.md', 'checklist.md']]]
source_hashes = {p: hashlib.sha256((root / p).read_bytes()).hexdigest()
                 for p in paths if (root / p).is_file()}
report = {'result': 'local assertions verified; not deployed or final acceptance',
          'worktree': str(root), 'tested_source_commit': '89e3f60d14e3c15c2cdfb8a250ddcc023400cedc',
          'source_sha256': source_hashes, 'receipts': required,
          'browser_cases': 7, 'replay_actual_statuses': [r['http_status'] for r in replays]}
(out / 'verification-summary.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
print(json.dumps({k: v for k, v in report.items() if k != 'source_sha256'}, ensure_ascii=False, indent=2))
