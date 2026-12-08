# 实际验证命令与边界

工作树 `C:/Users/GAN45/.codex/worktrees/r12-consistency-fixes/agent2`；Python `C:/Users/GAN45/agent2/.venv/Scripts/python.exe`。除明确写出的本地真实网页请求外，后端使用隔离内存SQLite，外部模型、runtime、queue、检索I/O按测试用例受控。没有运行服务器迁移或部署。

后端目录执行（最终完整集合，246通过2跳过，退出0）：

```powershell
$env:R12_EVIDENCE_DIR = (Resolve-Path ../outputs/r12-fix-20261208).Path + '/after'
$env:R10_EVIDENCE_DIR = $env:R12_EVIDENCE_DIR
$env:R11_EVIDENCE_DIR = $env:R12_EVIDENCE_DIR
& C:/Users/GAN45/agent2/.venv/Scripts/python.exe -m pytest apps/experiments/tests/test_r12_generation.py apps/experiments/tests/test_r12_boundaries.py apps/experiments/tests/test_r9_constraints.py apps/experiments/tests/test_r10_constraints.py apps/experiments/tests/test_r11_constraints.py apps/experiments/tests/test_r12_workspace.py apps/experiments/tests/test_workspace_assessment.py apps/experiments/tests/test_direct_experiment.py apps/experiments/tests/test_design_privacy.py apps/experiments/tests/test_assessment_concurrency.py apps/experiments/tests/test_assessment_workers.py apps/agents/tests/test_r12_research.py apps/agents/tests/test_r9_evidence.py apps/agents/tests/test_r10_direct_research.py apps/agents/tests/test_research_protocol.py apps/agents/tests/test_lab_agent.py apps/agents/tests/test_agents.py apps/agents/tests/test_web_search.py apps/agents/tests/test_course_assistant.py apps/agents/tests/test_streaming.py -q
```

最后收紧逐选项完整重生成后定向检查22通过，与上述集合重叠，不累计：

```powershell
& C:/Users/GAN45/agent2/.venv/Scripts/python.exe -m pytest apps/experiments/tests/test_r12_generation.py apps/experiments/tests/test_r12_boundaries.py -q
```

完整私密G1原句（本地private，日志/响应勿公开转发）：从基线只读git archive快照的backend目录和修复树backend目录分别执行：

```powershell
# 基线快照backend；结果1通过，记录原候选被200返回
& C:/Users/GAN45/agent2/.venv/Scripts/python.exe -c "import conftest,pytest; raise SystemExit(pytest.main(['-c','pyproject.toml','../../private/test_exact_g1.py','-q']))"
# 修复工作树backend；结果2通过，持续矛盾409、完整Python内容重生成200
& C:/Users/GAN45/agent2/.venv/Scripts/python.exe -c "import conftest,pytest; raise SystemExit(pytest.main(['-c','pyproject.toml','../outputs/r12-fix-20261208/private/test_exact_g1.py','-q']))"
```

前端目录执行：

```powershell
# 28通过，退出0
node node_modules/vitest/vitest.mjs run apps/teacher-web/src/components/lab-design.test.tsx apps/teacher-web/src/components/assessment-questions.test.tsx apps/teacher-web/src/components/extension-requests.test.tsx apps/student-web/src/pages/assessment.test.tsx
# 24通过，退出0
node node_modules/vitest/vitest.mjs run apps/student-web/src/components/student-api-ui.test.tsx
# 三端和共享包退出0
npm run typecheck
# 修改文件退出0
node node_modules/eslint/bin/eslint.js apps/teacher-web/src/components/lab-design.tsx apps/teacher-web/src/components/lab-design.test.tsx packages/api-client/src/assessment.ts --max-warnings=0
# 全库退出1；既存lab-environments.tsx:20:17 react-refresh/only-export-components
npm run lint
```

Ruff实际检查了最终27个代码/文档文件中的修改Python和新测试；日志`ruff-check-final.txt`退出0。代码提交前`git diff --check`、`git diff --cached --check`退出0；本次新交接同样检查。

本地真实网页工具（没有模型；查询由脚本给定；原A/B完整prompt）：

```powershell
# backend目录
$env:PYTHONPATH = (Get-Location).Path
& C:/Users/GAN45/agent2/.venv/Scripts/python.exe ../outputs/r12-fix-20261208/network-smoke.py
```

实际浏览器从工作树Vite启动，本地受控HTTP middleware：

```powershell
node frontend/node_modules/vite/bin/vite.js --config outputs/r12-fix-20261208/browser/vite.config.mjs
ego-browser nodejs -e "await import('file:///C:/Users/GAN45/.codex/worktrees/r12-consistency-fixes/agent2/outputs/r12-fix-20261208/browser-01.mjs')"
```

顺序执行本轮browser-01至05，依赖每轮返回快照定位与TaskSpace 69，不应盲目重放旧refs；最后browser-finish关闭。fixture内应用模式用于单独验证前端；后端模式与语义门禁另由真实认证Django接口测试验证。Vite进程已停止，空间已关闭。没有把受控HTTP当真实AI或完整部署后浏览器验收。
