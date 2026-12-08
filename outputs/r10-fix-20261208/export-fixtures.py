import hashlib
import json
from pathlib import Path

out = Path(__file__).resolve().parent
root = out.parents[1]
cases = ['direct-success', 'direct-failure', 'direct-unrelated', 'direct-unsupported',
         'direct-mixed', 'direct-partial', 'course-only']
rows = [json.loads((out / (case + '-response.json')).read_text(encoding='utf8')) for case in cases]
data = {'provenance': 'Unedited JSONRenderer(message_data(persisted answer)) from test_r10_direct_research.py; isolated SQLite, controlled model/page/dispatch',
        'source_sha256': hashlib.sha256((root / 'backend/apps/agents/tests/test_r10_direct_research.py').read_bytes()).hexdigest(),
        'cases': rows}
target = root / 'frontend/apps/student-web/src/components/__fixtures__/r10-direct-research.json'
target.parent.mkdir(exist_ok=True)
target.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf8')
print(target, len(rows), 'actual serialized responses')
