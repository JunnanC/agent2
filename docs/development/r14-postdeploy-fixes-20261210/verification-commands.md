# PR 分支实际执行命令与结果

均在隔离工作区执行。Python 使用原项目虚拟环境，前端复用已安装依赖。所有原始日志仅写入原项目 `outputs/r14-postdeploy-fixes-20261210/private/pr-*.log`，未上传私有响应。没有执行migrate。

| cwd | 实际命令 | 实际结果 |
|---|---|---|
| backend | `python -m pytest apps/experiments/tests apps/agents/tests apps/workspaces/tests apps/reports/tests apps/labtemplates/tests -q --nomigrations --tb=short` | 466通过，3跳过 |
| backend | `python -m pytest -c pyproject.toml <private/pr-exact/test_exact_replay.py> -q --nomigrations --tb=short` | 1通过，逐条6个真实历史输入+受控候选；原输入未上传 |
| backend | `python -m ruff check apps education_experiment_platform` | 通过 |
| backend | `python -m mypy --follow-imports=silent apps/experiments/design_views.py apps/experiments/draft_constraints.py apps/experiments/draft_semantics.py apps/experiments/assessment.py apps/experiments/assessment_explanations.py apps/experiments/workspace_assessment.py apps/workspaces/tasks.py apps/workspaces/runtime.py apps/agents/course_research.py apps/agents/research_answer.py apps/agents/research_evidence.py apps/experiments/tests/test_r14_postdeploy.py apps/experiments/tests/test_r14_workspace.py apps/agents/tests/test_r14_research.py` | 14文件通过 |
| backend | `python manage.py check --settings=education_experiment_platform.settings.test` | 无问题 |
| backend | `python manage.py makemigrations --check --dry-run --settings=education_experiment_platform.settings.test` | No changes detected |
| frontend | `npm test -- --reporter=dot --maxWorkers=4` | 70文件，361通过 |
| frontend | `npm run typecheck` | 通过 |
| frontend | `npm run build` | 三端通过；chunk大小提示保留 |
| frontend | `npm run lint` | 既有lab-environments.tsx Fast Refresh导出规则1项失败 |
| frontend | `npx eslint --max-warnings=0 <git diff --name-only中的所有前端TS/TSX文件>` | 通过，文件清单可由PR diff复现 |
| root | `git diff --check` | 通过 |

上述全部为本地验证。未执行真实联网模型、线上服务部署、MySQL并发和Docker资源运行。
