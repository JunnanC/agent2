# 第九轮修复交接（未部署）

日期：2026-12-08，Asia/Shanghai。

## 版本和边界

- 原目录检查：`C:/Users/GAN45/agent2` 为 `codex/functional-test-fixes-20261207` / `11e19683d25df59b6f89bd2d40b2cf5ca6f6cef3`，报告与大量未跟踪文件已存在，均未改动。
- R8 工作树检查：`codex/r8-evidence-fixes` / `d438bed10a064250d6bcc6b8fb453ed188c75d1c`，当时干净。
- 本轮独立工作树：`C:/Users/GAN45/.codex/worktrees/r9-citation-constraints/agent2`，分支 `codex/r9-citation-constraints`，直接以 R8 提交为祖先，完整包含 R8。
- 已读取用户指定六份资料和最新总结、R9末节；历史报告、交接与证据未修改。本轮无服务器、SSH、部署、Docker/资源、合并、主分支推送或真实联网操作。

## 实际修复

1. 来源列表与正文引句分开解析。`[1] 标题 — URL`、同一行“来源：[1] …”校验来源标题/URL，不要求元数据逐字存在正文。保留 blockquote、引号及 `原文：[1] …` 的原句检查；错误来源、错编号、伪造句不获得支持。
2. CourseResearch 显式绑定本轮授权课程候选，不再按 citation_offset 无条件豁免。课程引句对课程正文，网页引句对相关且读取成功的网页正文；共享连续编号。生成和服务落库复用校验，错误引用重试后安全失败。网页支持状态单独统计，课程引用不冒充网页支持；来源元数据不写进正文 evidence。
3. 多选约束补原 R8“均AB正确、CD错误”、至少/至多/恰好、否定指导示例、题号与明确更正；无题号多题集合/数量作用域不明时拒绝。历史和当前要求合并检查；明确调整覆盖相同作用域旧要求，矛盾不静默成功。违例仍完整重生成一次，失败保留教师现有内容并给出约束原因；不截断答案。教师答案/解析、学生与隐藏用例隔离检查保持。

## 本地检查与证据

输出在 `outputs/r9-fix-20261208/`，未将受控结果当成联网、真实模型或服务器浏览器验收。

| 命令（相对工作树） | 退出码 | 结果 / 输出 |
| --- | --- | --- |
| `.venv Python -m pytest -q` R9新增两文件（最初输入） | 1 | 5 failed；其中3个接口缺幂等键，是测试输入问题，不把这3项当产品复现证据。`before.txt` |
| R8提交 `d438bed` 上运行正式新增测试（加入幂等键后） | 1 | 7 failed、2 passed：R8措辞/至少数/否定示例各失败，来源列表与课程引句失败。`r8-baseline-repro.txt` |
| 后端 pytest：web_search/research_protocol/streaming/lab_agent/r9_evidence/direct_experiment/workspace_assessment/r9_constraints | 0 | 102 passed，`backend-final5.txt`；R8引句格式兼容回归先失败再修复，前次 `backend-final.txt` 保留 |
| 后端 pytest R9两文件 | 0 | 26 passed，`r9-final.txt` |
| 后端 pytest r9_constraints（补题号、矛盾数量） | 0 | 20 passed，`constraints-final2.txt` |
| `npm.cmd test -- apps/student-web/src/components/student-api-ui.test.tsx apps/student-web/src/pages/assessment.test.tsx` | 0 | 26 passed，`frontend-final2.txt`；含课程引用/来源展示无网页误提示；jsdom有现存scrollTo提示 |
| `npm.cmd run typecheck` | 0 | 共享包和三端通过，`typecheck-final2.txt` |
| Ruff 修改路径 | 0 | `ruff-final.txt` |
| `manage.py makemigrations --check --dry-run --settings=education_experiment_platform.settings.test` | 0 | No changes detected，`makemigrations-test-settings.txt` |
| 同上未指定测试配置（首次尝试） | 1 | 本地缺MySQLdb，未访问业务库，`makemigrations.txt` |
| `git diff --check` | 0 | 通过 |

实际 Python：`C:/Users/GAN45/agent2/.venv/Scripts/python.exe`。后端cwd为本工作树/backend，Django pytest使用项目内存SQLite配置，模型与网页为mock。Frontend依赖junction只复用原目录node_modules；测试执行本工作树源代码。前端源码未改，本轮未重做生产构建。

## 尚待完成与局限

- 尚未部署；真实无URL目标发现、真实页面读取、真实模型多次生成、实际学生浏览器与workspace运行尚待统一验收。
- 约束解析是有限规则，不能声称任意自然语言均可靠；复杂题号范围/跨句语义仍需追加覆盖。网页普通无引号的概括性断言仍为UNVERIFIED，不冒充逐字证据。
- 不支持的复杂题号范围、冲突、多题无作用域在接口层会返回明确约束提示；自然语言任意改写仍有局限，真实模型稳定性需部署后测。

## 部署后统一验证：R8 + R9

1. 三端首末健康与实际后端提交、独立前端提交及六资产哈希，确认R8/R9提交祖先关系。R8已有workspace诊断字段迁移由部署负责人按流程处理，本轮未执行。
2. R8无URL搜索：真实发现具体相关官方页面、正文、标题、链接、逐字证据；无关页面不能RELEVANT/SUPPORTED。记录搜索/读取/相关性/引用诊断、消息ID和trace；零结果、认证、超时、解析、正文失败与部分成功分别验证；跨流DSML不外显。
3. R9指定URL原句加正常来源列表、仅课程、课程+网页混合引用均能返回；错编号、假原句、未读网页、未授权课程都被拦截；核对重试、落库消息、来源编号和学生提示一致。
4. R8/R9真实AI：原R8四题均AB措辞、至少/至多/恰好、否定示例、逐题要求和后续调整多次生成；违规须完整重生成，仍错清晰失败，教师已有内容保留。原指导未经人工清理保存/重开/发布，教师复选框、私有解析、学生控件、全对/漏选/多选/空白及两端判分；题干/指导/响应/最终结果无答案或隐藏数据泄露。
5. R8新未交卷编程任务：workspace阶段码/trace、失败重试真实PENDING并重新派发、仅RUNNING允许运行；超时→自动保存/刷新恢复→正常运行→最终判题及隐藏数据隔离。既有R8任务已交卷20/100不用作运行复验；原未交卷任务和12/15截止保持。
6. R8延期两入口、单列表/筛选/表单、409单决定、拒绝不改截止、到期批准恢复与草稿并发412/B内容保留；长姓名真实极值、环境恰好120字持久化/接口绕过仍待补测。同名唯一性不擅加约束。
