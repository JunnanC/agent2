"""Local-only R10 receipts. No deployment, business DB, or remote model/page calls."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time

WT = Path(__file__).resolve().parents[2]
ROOT = Path('C:/Users/GAN45/agent2')
OLD = ROOT / 'outputs/regression-20261208-predeploy-r10'
OUT = WT / 'outputs/r10-fix-20261208'
PY = ROOT / '.venv/Scripts/python.exe'
OUT.mkdir(parents=True, exist_ok=True)

def git(*args, root=WT):
    return subprocess.check_output(['git', *args], cwd=root, encoding='utf8').strip()

def historical_hashes():
    paths = [ROOT / name for name in ['functional-test-report-2026-12-07.md', 'bugfix-handoff-2026-12-07.md']]
    for parent, dirs, files in os.walk(OLD):
        dirs[:] = [d for d in dirs if d not in ['node_modules', '__pycache__', 'browser-cache']]
        paths.extend(Path(parent) / f for f in files)
    return {str(p.relative_to(ROOT)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}

def snapshot(label):
    data = {'worktree': str(WT), 'commit': git('rev-parse', 'HEAD'),
            'branch': git('branch', '--show-current'),
            'status': git('status', '--porcelain=v1', '--untracked-files=all'),
            'original_commit': git('rev-parse', 'HEAD', root=ROOT),
            'original_status': git('status', '--porcelain=v1', '--untracked-files=all', root=ROOT),
            'r9_status': git('status', '--porcelain=v1', root=Path('C:/Users/GAN45/.codex/worktrees/r9-citation-constraints/agent2')),
            'historical_sha256': historical_hashes(),
            'ancestors': {c: subprocess.run(['git', 'merge-base', '--is-ancestor', c, 'HEAD'], cwd=WT).returncode == 0
                          for c in ['d438bed10a064250d6bcc6b8fb453ed188c75d1c', 'e0ca48fb653dbb1e24a631fcaaebb396b046882d', 'f3d23c24dc529727a627a1ad4b5f842113a92291']}}
    (OUT / f'version-{label}.json').write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf8')
    if label == 'end':
        before = json.loads((OUT / 'version-start.json').read_text(encoding='utf8'))
        assert data['historical_sha256'] == before['historical_sha256'], 'Historical evidence changed'
        assert data['original_status'] == before['original_status'], 'Original directory state changed'
    print(label, data['commit'], data['branch'], 'history files:', len(data['historical_sha256']))

def initialize():
    snapshot('start')
    for name in ['test_r10_independent.py', 'test_r10_state.py', 'replay-constraint-api-probes.py', 'replay-boundary-probes.py']:
        code = (OLD / name).read_text(encoding='utf8').replace('worktrees/r9-citation-constraints', 'worktrees/r10-parser-research-status')
        (OUT / name).write_text(code, encoding='utf8')
    doc = WT / 'docs/r10-fix'
    doc.mkdir(parents=True, exist_ok=True)
    docs = {
        'spec.md': '# R10修复范围\n\n仅修复完整答案保留要求误拒、直接URL读取研究状态丢失。使用包含R8/R9的指定提交。完整四题AB通过，ABD整份重生成且持续违规明确拒绝；不改写答案。直接读取与搜索、相关性和引用支持分开表达，无网页活动不产生网页状态。历史报告/证据只读，隐藏原输入只在私密目录读取。本地隔离数据库和mock，不部署或访问服务器。',
        'plan.md': '# R10修复设计\n\n为答案主体正则补完整分组，保持约束语义边界及既有歧义拒绝。研究summary依据实际网页活动返回，保留未搜索语义；前端针对直接读取失败提供准确提示。通过实际research_answer→process_agent_message→message_data输出响应，生成前端测试fixture；覆盖成功、失败、无关、伪造、混合、部分成功和纯课程。',
        'task.md': '# R10任务\n\n1. 核对版本、只读资料和历史哈希；复制原脚本独立复现两缺陷。\n2. 补完整提示/重生成和持久化研究状态回归测试，保存实际响应。\n3. 修业务解析、summary及前端提示。\n4. 跑受影响后端、前端、三端类型及静态检查；实际浏览器可用时核验真实序列化响应。\n5. 复核历史哈希与工作树，单独交接及本地提交，不推送、不部署。',
        'checklist.md': '# R10本地验收清单\n\n- [ ] 两条原失败链路独立复现，保存响应和失败断言\n- [ ] 完整四题AB及私密原R8提示通过；ABD完整重生成或拒绝\n- [ ] 数量/否定/范围/历史/冲突/隐私保持\n- [ ] 直接读取状态经实际生成、落库、序列化及前端响应验证\n- [ ] 成功/失败/无关/不支持/混合/部分成功/纯课程覆盖\n- [ ] 受影响后端、前端和三端类型检查完成\n- [ ] 实际浏览器证据或明确未完成\n- [ ] 历史只读核对、独立交接、完整提交和状态已记录\n\n以上仅为本地验证；服务器未部署，最终验收未完成。',
    }
    for name, body in docs.items():
        (doc / name).write_text(body + '\n', encoding='utf8')

if sys.argv[1] == 'initialize':
    initialize()
    sys.exit()
if sys.argv[1] == 'snapshot-end':
    snapshot('end')
    sys.exit()

label, kind = sys.argv[1:3]
backend = ['apps/agents/tests/test_web_search.py', 'apps/agents/tests/test_research_protocol.py', 'apps/agents/tests/test_streaming.py', 'apps/agents/tests/test_lab_agent.py', 'apps/agents/tests/test_r9_evidence.py', 'apps/experiments/tests/test_direct_experiment.py', 'apps/experiments/tests/test_workspace_assessment.py', 'apps/experiments/tests/test_r9_constraints.py']
commands = {
    'original': ([str(PY), '-m', 'pytest', '-v', '-s', str(OUT / 'test_r10_independent.py'), str(OUT / 'test_r10_state.py') + '::TestDiagnostics::test_direct_url_success_keeps_explicit_research_status'], WT / 'backend'),
    'backend': ([str(PY), '-m', 'pytest', '-v', *backend, 'apps/experiments/tests/test_r10_constraints.py', 'apps/agents/tests/test_r10_direct_research.py'], WT / 'backend'),
    'new': ([str(PY), '-m', 'pytest', '-v', '-s', 'apps/experiments/tests/test_r10_constraints.py', 'apps/agents/tests/test_r10_direct_research.py'], WT / 'backend'),
    'frontend': (['npm.cmd', 'test', '--', 'apps/student-web/src/components/student-api-ui.test.tsx', 'apps/student-web/src/pages/assessment.test.tsx'], WT / 'frontend'),
    'typecheck': (['npm.cmd', 'run', 'typecheck'], WT / 'frontend'),
    'supplemental': ([str(PY), '-m', 'pytest', '-v', '-s', str(OUT / 'test_r10_state.py')], WT / 'backend'),
    'replay-api': ([str(PY), str(OUT / 'replay-constraint-api-probes.py')], WT / 'backend'),
    'private-prompt': ([str(PY), '-m', 'pytest', '-v', '-s', str(OUT / 'test_r8_private_prompt.py')], WT / 'backend'),
    'safety': ([str(PY), '-m', 'pytest', '-v', 'apps/agents/tests/test_agents.py'], WT / 'backend'),
    'ruff': ([str(PY), '-m', 'ruff', 'check', 'apps/agents/course_research.py', 'apps/agents/research_answer.py', 'apps/agents/tests/test_r10_direct_research.py', 'apps/agents/tests/test_research_protocol.py', 'apps/experiments/draft_constraints.py', 'apps/experiments/tests/test_r10_constraints.py', 'apps/experiments/tests/test_r9_constraints.py'], WT / 'backend'),
    'frontend-lint': (['npx.cmd', 'eslint', 'apps/student-web/src/components/course-agent.tsx', 'apps/student-web/src/components/student-api-ui.test.tsx'], WT / 'frontend'),
    'diff-check': (['git', 'diff', '--check'], WT),
}
args, cwd = commands[kind]
env = os.environ.copy()
env.update(PYTHONUTF8='1', PYTHONIOENCODING='utf-8', DJANGO_SETTINGS_MODULE='education_experiment_platform.settings.test', R10_EVIDENCE_DIR=str(OUT))
started = time.time()
result = subprocess.run(args, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding='utf8', errors='replace')
(OUT / f'{label}-output.txt').write_text(result.stdout, encoding='utf8')
receipt = {'command': args, 'cwd': str(cwd), 'commit': git('rev-parse', 'HEAD'), 'diff_sha256': hashlib.sha256(subprocess.check_output(['git', 'diff', 'HEAD'], cwd=WT)).hexdigest(), 'exit_code': result.returncode, 'seconds': round(time.time()-started, 2), 'database': 'isolated SQLite memory', 'model_web_dispatch': 'controlled mocks', 'server_access': False}
(OUT / f'{label}-receipt.json').write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding='utf8')
print(json.dumps(receipt, ensure_ascii=False))
print(result.stdout[-6000:])
sys.exit(result.returncode)
