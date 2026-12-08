# 第八轮修复交接（代码修复，未部署）

日期：2026-12-08（Asia/Shanghai）

## 证据与复现

读取了 `functional-test-report-2026-12-07.md` 顶部总结和文末“第八轮部署后回归”，以及 `bugfix-handoff-2026-12-07.md`、`outputs/regression-20261208-deployed-r8/handoff-findings.md`、`evidence-summary.json`、`r7-fix-handoff-read.md`。R8 无 URL 消息 `01M99RAXRZV8RD8PZC6MZ1DQYV`、trace `8141e45aaeaf09ee4f4f4dd2c094279f` 的真实来源只有 Python 下载页和菜鸟教程；修复前受控重放仍返回 `FOUND/RELEVANT/SUCCEEDED/SUPPORTED`。重放脚本和输出：`outputs/r8-fix-20261208/replay-before.py`、`replay-before.json`。

实际浏览器只读核对 `/api/v2/health`：三端基线自报后端 `639d9d13d04a231e6e3c00db53cfef5461e51b10 / 0.15.0-p15 / v2-p15`，没有修改服务器或部署。Ego Lite 报告有可用更新，本次未升级。

## 已修复

1. `CourseResearch` 以问题内容和正文内容分别判断候选相关性；Python/排序场景需要排序主题词，语言名或域名单独命中不再足够。无关候选可进入有限正文读取和实际页面链接发现，但保持 `DISCOVERY_ONLY`，不升级为目标资料。
2. 查询改写最多 3 次，正文读取最多 5 页；页面实际链接只做有限发现，禁止硬编码目标 URL 或原文。
3. 保存逐次搜索、读取、相关性、失败错误码、来源链和消息/trace 关联的白名单诊断。认证、超时、解析、正文读取失败分别保留错误类别；未知异常不伪装零结果。
4. 正文证据按 6000 字和逐字引用段落保存；`validate_answer` 要求引用编号对应相关、实际读取正文中的原句。无依据引用会要求重新生成，并最终为 `NO_RELIABLE_SOURCE`。
5. 学生端只在搜索成功、目标正文相关、正文读取和引用支持同时成立时显示“已读取网页资料”；无关/部分/无引用状态分别提示局限。原始 DSML 不显示。
6. workspace 准备失败现在记录应用阶段码和 trace；点击重试会从 `FAILED` 回到真实 `PENDING` 并重新派发准备任务，运行按钮仍要求 `RUNNING`。没有伪造 READY 或吞错。
7. AI 多选草稿增加明确正确选项集合/数量约束检查。违例时重新生成完整题干、选项、解析和私有答案；仍失败则拒绝，不截断答案集合或改写语义。已有教师答案和学生隔离校验保持。

## 验证

- 修复前 R8 重放：误报 `FOUND/RELEVANT/SUCCEEDED/SUPPORTED`。
- 修复后同一重放：`NO_RELEVANT_RESULTS / SUCCEEDED / SUCCEEDED / NOT_CITED`，两个实际来源均保留为无关页面；逐步诊断包含 3 次搜索和两次读取。输出：`outputs/r8-fix-20261208/replay-after.json`。
- 后端研究、协议、流式、实验、编程、隐私回归：`99 passed`（`outputs/r8-fix-20261208/tests-final2.txt`；新增研究专门断言另见 `tests-research-final.txt`）。
- 前端学生助手测试：16 passed（`frontend-tests-final.txt`）。三端 TypeScript typecheck 通过（`typecheck-after.txt`）。
- Ruff 相关后端路径通过；`git diff --check` 通过。
- 真实联网边界：本轮仅用浏览器只读健康接口和已保存 R8 响应重放；未把本地受控重放写成真实联网成功，也未部署。

## 未修复、外部阻塞、未验证

- R8 编程任务仍没有真实执行 ID；本地只修复应用层重试状态和诊断，服务器为何准备失败没有足够应用外证据，未检查 Docker、容器、资源、进程、额度、SSH 或部署。
- 真实浏览器部署后的无 URL 搜索、诊断字段、编程重试必须在部署本提交后重新验证。指定 URL 的真实读取链在 R8 已通过，但部署后仍需确认引用段落字段。
- 认证失败、超时、解析失败、正文读取失败的已有受控测试不代表这些故障已在真实服务器演练；部分成功及引用组合仍需部署后复验。
- 长姓名极值、环境恰好 120 字持久化/接口绕过、R8 编程超时/正常/最终运行、最终运行隐藏用例仍未验证。
- 前端独立构建提交未知；本文件不将后端提交代替前端构建身份。

## 部署后复验步骤

1. 记录三端健康接口首末版本和前端六资产身份，确认部署版本与本提交对应。
2. 用新的“回归R8”测试数据执行无 URL `sorted()` 稳定性问题：保存消息、trace、逐次诊断；确认有限改写和实际页面链接发现，仍找不到相关页面时显示未找到，不显示已读取支持。
3. 用新的“回归R8”指定 URL问题确认标题、可点击 URL、来源编号、引用原句均来自 `web_sources[].evidence`，并检查消息/trace 诊断无凭据和原始协议。
4. 在新的“回归R8”编程任务中记录 workspace POST/GET、重试后的状态、阶段码和 trace；只有 `RUNNING` 才启用运行。若仍 FAILED，交接应用 trace 和阶段码，不推断基础设施原因。
5. 对无关来源、正文读取失败、部分成功、无引用和无依据引用核对前端提示；执行故障注入时单独标记为受控结果。

## 修改与提交

独立工作树：`C:\Users\GAN45\.codex\worktrees\r8-evidence-fixes\agent2`

分支：`codex/r8-evidence-fixes`

修复说明与验收文档：`docs/r8-fix/spec.md`、`plan.md`、`task.md`、`checklist.md`

## PR 前检查补充

- 修正 workspace 重试测试的嵌套 with（SIM117），全后端 Ruff 0.13.1 检查通过。
- 当前完整相关后端测试 101 项通过；学生助手与 assessment 前端测试 25 项通过。
- 三端类型检查与三端生产构建通过（构建仍有现存大 chunk 提示）。
- `makemigrations --check --dry-run` 返回 No changes detected；`git diff --check` 通过。
- 输出记录：`outputs/r8-fix-20261208/pr-backend-tests.txt`、`pr-frontend-tests.txt`、`pr-typecheck.txt`、`pr-build.txt`。这些是本地受控检查。
