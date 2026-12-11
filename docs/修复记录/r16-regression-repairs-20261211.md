# 独立回归修复与 PR 验证（2026-12-11）

本次变更从 `main` 的 `931a19499244f62c9f06940a86501f7324ce887d` 建立独立分支，只移植本轮增量。原工作区中的其他未提交改动及历史证据保留。私有候选、服务器日志、凭据和测试脚本不纳入本 PR。

## 行为与责任层

| 组 | 责任层与修改 | 验证边界 |
|---|---|---|
| BUG-01 | 逐题完整答案集合进入生成契约；重试不再回传失败整稿；必要时完整重建失败题并重审整个集合 | 修复代码连接真实 AI，四题完整集合 AB、AC、BD、ABC；整数表达式逐项独立计算 |
| BUG-02 | 解析逐句断言覆盖，核对排序主次键因果、稳定分组及 reverse 接口效果与实现的区别；答案正确不能替代解析正确 | 原 G1 第 2、3 题反例拒绝，新真实候选逐题核对；模型早期漏判保留在私有证据 |
| BUG-03 | 忽略“其余题不变”中的非答案范围，识别“更新”及指定题重生成；只投影目标完整题契约 | 两种原文在 50 题背景上真实 AI 局部更新成功，完整覆盖另行成功 |
| BUG-04 | “总共生成”“总共恰好”等进入总数约束，混合分项冲突在模型调用前明确拒绝 | 两种原文请求级回归返回 409，受控调用计数为零；不以线上 HTTP 状态推断零调用 |
| BUG-05 | multipart 原始 JSON 字符串先解码，context 按字段校验；保留文件、existing_questions 和历史上下文契约 | 实际 multipart 请求级回归及真实 AI 文档上传成功；畸形输入仍拒绝 |
| BUG-06 | 明确的运行适配器预算拒绝进入容量等待，未知失败仍 FAILED；已整体交卷的工作区进入回收，释放计算容器而保留卷和记录 | 真实 worker cause 为适配器 403 容器预算耗尽；准备门禁、等待、回收本地回归通过，未调共享额度或删容器制造成功 |
| BUG-07 | 区分代码、概念标签与引文；规范化 blockquote 外层引号，核对已观察标题；修复编号前后格式和失败回答重试；瞬态读取最多一次重试并计入原预算 | 真实 AI 普通来源列表、原句前后编号、无 URL 搜索均有已读正文支持；伪造原句/标题/编号仍拒绝 |
| BUG-08 | 按用户新规则取消本轮补做恢复改动，以教师重新选学生发布独立任务验收 | 新任务独立且未作答，原任务成绩和提交历史保留；没有增加补做或二次整体提交迁移 |
| BUG-09 | 新增只读授权会话查询，按用户、选课、课程、任务、当前 profile 和 mode 恢复；不采信旧内存指针 | 同次登录刷新恢复有前后端回归；新登录仍按 last_login_at 隐藏旧消息和来源，真实退出/登录可见记录为空 |

## 本 PR 分支验证

以下在独立 worktree 上重新执行，与之前脏工作区计数分开。

| 命令 | 结果 | 退出码 |
|---|---|---:|
| `python -m pytest -q --migrations --tb=short -r s` | 929 passed，4 skipped | 0 |
| `npm test -- --maxWorkers=4` | 368 passed，70 files | 0 |
| `python -m ruff check .` | 通过 | 0 |
| `python manage.py check --settings=education_experiment_platform.settings.test` | 通过 | 0 |
| `python manage.py makemigrations --check --dry-run --settings=education_experiment_platform.settings.test` | 无迁移漂移 | 0 |
| `npm run typecheck` | 通过 | 0 |
| `npx tsc -p e2e/tsconfig.json --noEmit` | 通过 | 0 |
| `npm run build` | 三端构建通过 | 0 |
| `uv lock --check` | 通过 | 0 |
| `git diff --check` | 通过 | 0 |
| `python -m mypy apps education_experiment_platform` | 既有 458 errors / 57 files 仍存在 | 1 |
| `npm run lint` | 既有 lab-environments.tsx:20 FastRefresh 规则 1 错 | 1 |
| `python -m unittest discover -s scripts/cd -p 'test_*.py'` | Windows 上 25 项通过、1 个模块因无 fcntl 导入失败；Linux CI 执行该套件 | 1 |

后端 4 个 skip 中，3 个需要真实 MySQL 行锁，1 个是未提供可选导入工作簿；未把跳过项计为通过。前轮脏工作区的 mypy 为 463，独立基线也为 463；本 PR 基于 main，实际重新检查为 458。PR 未包含两个既有 `.tmp/bug-review.tsx` 文件，因此 ESLint 为产品源码既有的 1 错。

## 真实验证与发布前置

真实 API/浏览器复现使用独立测试任务；修复代码的真实 AI 验证使用隔离 SQLite 和实际配置的模型，没有伪造模型、判题、工作区或提交记录。两类结果不能混称修复已在线上发布。历史证据 10,255 项 SHA-256 全部一致。

本 PR 不部署。线上新 Python/C/Java/Go 工作区链仍受适配器的 4 容器预算阻塞；需要发布修复后的生命周期回收后，才具备继续验证新工作区运行链的条件。应保留实际运行镜像已有的 p02 所有权、资源命名和隔离补丁，不能用旧工作区整文件覆盖运行配置。

私有 AI/worker 候选诊断默认关闭，启用需受限目录。原始候选与服务器日志保存在本地私有证据，不进入学生 API 或本 PR。
