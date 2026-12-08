# R10缺陷修复交接（本地完成，未部署）

日期：2026-12-08（Asia/Shanghai）。本交接与执行证据独立新建；测试聊天维护的主报告及 `outputs/regression-20261208-predeploy-r10/` 保持只读。

## 版本和范围

- 独立工作树：`C:/Users/GAN45/.codex/worktrees/r10-parser-research-status/agent2`
- 分支：`codex/r10-parser-research-status`
- 基础完整提交：`f3d23c24dc529727a627a1ad4b5f842113a92291`，祖先检查确认修复前就包含R8 `d438bed10a064250d6bcc6b8fb453ed188c75d1c` 和R9 `e0ca48fb653dbb1e24a631fcaaebb396b046882d`。
- 最终代码提交：`89e3f60d14e3c15c2cdfb8a250ddcc023400cedc`。不推送、不建PR、不部署、不访问服务器、SSH、业务数据库、Docker或资源调度。
- 开始/结束状态、原目录状态、R9工作树状态与原第十轮全部历史证据SHA-256见 `version-start.json`、`version-end.json`。提交后源文件工作树干净；原目录开始到结束完全相同。

## BUG-R10-01 / P2：合法答案约束误拒

修复前已在隔离SQLite Django TestCase复现完整四题请求，带有效教师认证/CSRF及幂等键，指定4道MULTIPLE_CHOICE、每题4选项、答案AB、至少2个正确且保留教师完整答案和解析。受控生成器不曾调用（0次），接口实际返回409 STATE_CONFLICT。完整原R8提示从测试聊天 `private-raw` 原地只读加载，不复制到普通测试日志/交接；原SHA-256为 `2cd0d0b79a80d45e08748ac2eaba54ae79f28251224b5b58077216912b4370d3`。修复前单条解析错误已另存 `before-independent-results.json`、`before-output.txt`。

根因是 `draft_constraints.py` 可疑答案表达式将 `_SUBJECT` 的备选正则直接拼进后缀，没有非捕获分组，造成“每题保留完整教师答案集合和解析”被误识别成坏答案集合。加分组后普通保留/解释/完整解析文本不构成新集合。完整四题原提示实际返回200，四题题型、题干、选项、答案及私有解析全部核对；原R8私密完整输入也通过。完整四题任意ABD会执行第二次完整生成；新题干、所有选项、答案集合和解析均核实为新版本。若再产出ABD，接口经两次生成后明确返回409。没有截答案或降低约束。

数量规则正反、否定示例、逐题集合、历史及局部调整、矛盾/歧义、隐藏数据隔离由R9测试和原失败脚本重放保持覆盖。边界用例把 malformed answer和区间范围继续判为不可靠。

## BUG-R10-02 / P2：直接URL研究状态丢失

修复前按旧证据新建不可变消息，从真实 `research_answer` mock模型规划、工具直接读取受控网页、逐字引用校验、`process_agent_message` 写入隔离数据库，到 `message_data` JSON响应完整执行：引用CITED、实际正文支持true、DIRECT_URL及READ/SUCCEEDED诊断存在、搜索0次，但 `research_status=null`。原实际响应位于 `before-supplemental-results.json`。旧直接URL完整复现测试的消息不可变错误曾被旧交接明确为测试设置失败，本轮以新建消息方式运行。

`CourseResearch.summary()`现在按实际研究诊断活动保留状态。指定URL成功返回 `provider=DIRECT_URL`、`search_status=NOT_ATTEMPTED`、正文读取SUCCEEDED、相关RELEVANT、引用SUPPORTED；`web_search`仍null。`research_answer`对明确提供URL不强制调用搜索；无搜索制造。没有直接或搜索网页活动的授权纯课程消息仍 `research_status=null`。前端新增直接读取失败及未尝试读取时的准确提示，并保留无关、未支持和部分成功文案。

实际生成→保存→序列化覆盖：URL读取成功、读取失败、无关正文、伪造/不支持引句、课程+网页编号混合、直接URL双链接部分成功、纯课程。实际响应与调用次数在 `*-response.json` 中；七份响应构成前端fixture，`source_sha256` 记录于fixture及校验摘要。安全验证编号、授权、真实正文支持都由原有验证链完成；不以有来源元数据判支持。引用通过响应：正文 `[1]`/`[2]`正确、web_sources正文逐字且supported true、search_calls=0。

## 本地验证结果

所有命令由 `run-checks.py` 运行，收据记录cwd、完整argv、提交、源码差异哈希、退出码、数据库/依赖mock边界。

| 检查 | 实际结果 | 输出/收据 |
| --- | --- | --- |
| 复制并重放原R10独立脚本，新增API真实响应断言 | 32 passed；含完整提示409→200以及范围/引用测试 | `before-output.txt`、`after-original-output.txt`、`after-original-receipt.json` |
| 原R8隐藏要求完整输入（私密文件直接读取，普通日志仅hash） | 1 passed；无parse error，AB成功，ABD违反 | `private-prompt-output.txt`、`exact-r8-full-prompt-after.json` |
| 原R10补充状态/搜索失败/来源链接/state测试 | 9 passed；包括实际持久化直接URL回归 | `supplemental-final-output.txt`、`supplemental-results.json` |
| 新增后端复现/边界/状态集成测试 | 20 passed | `new-final-output.txt`；接口逐条证据为 `test_*_response.json`，状态序列化为 `direct-*-response.json` |
| 相关研究、协议、流、实验、私有答案、workspace/并发后端组（按原8个基线文件并加入新用例） | 106 passed；不是按退出码推定 | `backend-final2-output.txt`、`backend-final2-receipt.json` |
| 代理安全/授权隔离 | 7 passed | `safety-final-output.txt`、receipt |
| 第九轮原始接口约束边界重放 | 4个实际HTTP响应：AB重生200，至少3但AB为409，否定AB示例而实际AC为200，原R8一题ABD为409 | `replay-api-final-output.txt`、`constraint-api-probes-results.json` |
| 前端student API及assessment组件（jsdom） | 33 passed；含7种从后端实际JSONRenderer响应导入的页面状态 | `frontend-final3-output.txt`、`frontend/apps/student-web/src/components/__fixtures__/r10-direct-research.json` |
| 学生、教师、管理端和共享API包 TypeScript | 退出0 | `typecheck-final-output.txt`、receipt |
| Ruff、前端 ESLint、diff --check | 全部退出0 | 对应 `*-output.txt`、`*-receipt.json` |

现有第十轮102项基线包含 `test_r9_constraints.py::Fixture` 重复收集的16项（历史stdout已只读核对）。改为模块导入后基础组86项，再加R10约束/直读20项为106项。新增20项单独可复核；旧独立脚本32项、补充9项不与主集合简单相加。

## 浏览器证据

ego-browser v0.6.4.28 本地Chromium打开本地Vite 5181，运行工作树实际CourseAgent源码；fixture来自上述真实Django应用落库、JSONRenderer响应，不是手工理想状态。七种实际响应的截图、页面快照和HTTP fixture回放journal均留在本目录：`browser-results.json`、`browser-*.txt`、`browser-*.png`、`browser-api-responses.jsonl`。页面可见直接URL成功/失败提示，course-only没有网页状态提示。混合引用截图显示课程 `[1]`/网页 `[2]`。未运行三端登录路由或服务器。

Ego Lite提示有可用更新，本轮未升级。首轮locator试错后七场景截图已完成。额外尝试展开混合来源时，工具text locator对拆分文本的精确匹配超时，该额外展开截图未完成；未将此脚本失败算产品缺陷或声称展开截图通过。混合来源编号在已完成页面快照及jsdom实际响应测试中核对。Vite已停止，浏览器TaskSpace 64已关闭。

新增测试首跑因证据JSON写出datetime失败（7 failed /13 passed），随后使用API相同JSONRenderer修正；该设置错误不计产品缺陷。主组首轮105 passed/1 failed的旧协议断言要求直接URL summary=None，现已改为逐字段确认NOT_ATTEMPTED搜索及SUCCEEDED读取，修正后106 passed。重复执行结果不累加通过数；所有失败stdout保留。

## 未完成及部署后复验

- 未部署；没有真实模型、真实外网检索或服务器验收，也没有宣称最终功能验收通过。
- 部署到含本修复且保留R8/R9的版本后，先记录三端健康版本/提交及前端构建身份与资产SHA-256。
- 用不含隐藏用例的公开R8四题AB完整提示实际AI生成，另验证一题ABD触发整份重生成；若持续ABD须安全拒绝。教师侧核对答案和解析，确认学生侧隔离。
- 通过新助手会话直接读取指定URL；验证无搜索、正文读取、相关性、CITED及来源逐字正文均真实匹配，刷新后研究状态仍在，前端显示正确提示。分别测试失败、无关正文、未支持引用、课程+网页混合和部分成功。
- 纯授权课程引用须仍无网页研究状态；错误编号、伪造/未授权引用继续拒绝。
- 真实无URL发现/模型、完整三端登录路由、真实workspace/编程运行以及R8/R9累计部署后验收均未完成。沿用测试聊天累计清单，后续另行执行，不把本地mock成功当服务器结果。
- 部署及服务器复验由负责人后续执行并另行判断。
