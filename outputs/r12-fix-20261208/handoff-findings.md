# R12 独立修复交接：待部署后验收

2026-12-08，Asia/Shanghai。本轮已实际完成授权范围的应用代码修复、必要回归、本地浏览器验证及提交。**未部署；未执行服务器迁移、共享助手/服务器配置变更、SSH、基础设施排查、PR创建/合并或任何推送。不能据此宣布服务器恢复或最终功能验收通过。**

用户后续补充（2026-12-08）：**服务器AI密钥已经配置且可用。** 此信息来自用户确认，本轮未新增服务器调用核验。下文“未配置”仅指本轮本地隔离测试环境，不能解释为服务器AI配置缺失或服务器调用不可用。修复代码尚未部署，真实AI验证仍待在运行本次修复代码的环境中执行。

## 版本与原证据保护

- 工作树：`C:/Users/GAN45/.codex/worktrees/r12-consistency-fixes/agent2`。
- 分支：`codex/r12-consistency-fixes`。
- 基线：`93ef58381d4d1ec26d4c725e73998ec823bf9625`，与 R12 自报后端一致；R8 0623a52f/d438bed1、R9 450dfe7a/e0ca48fb、R10 89e3f60d、R11 a6da30a8 全部为祖先，见 `baseline.json`。
- **完整业务修复提交：`222f2895d1560d596052371e8e48f81f921bb956`**。本交接单独提交，最终 HEAD 见本目录 `version.json`。无推送、PR或部署。
- 原目录 `C:/Users/GAN45/agent2` 的旧 HEAD `11e19683d25df59b6f89bd2d40b2cf5ca6f6cef3` 及未提交修改未纳入。原报告、最新交接、R12指定八份证据逐字读取并记录SHA-256；十份文件首末哈希一致，见 `read-inventory.json` / `read-inventory-final.json`。
- 遵循用户给定 AGENTS.md；仓库及父目录未发现额外适用 AGENTS.md。使用 mew-spec 落盘 spec/plan/task/checklist；用户已明确授权实际修复，未增加阶段审批。前端行为核验使用 ego-browser，实际新源码与受控HTTP边界见 `browser-receipt.json`。

## 三个新缺陷的原输入、修复前后实际

### BUG-R12-01 / P1：完整答案与题目语义、解析矛盾

R12原始证据：G1 trace `5d76528ec69fa7e24968b77dcb654d7c`，第3题已发布ID `01M9AWBDH03S9474TSGBQAHV8K`；G12 trace `2dcb1603ce08dd5dca635bc0abf2ccdf`。G1要求4道MULTIPLE_CHOICE、每题4选项、至少2正确，均AB正确CD错误，完整教师答案/解析；完整私密原句本轮从原证据只读复制到 `private/original-generation-prompt.txt`，不公开转发隐藏输入。

分层定位：结构化 `DraftChoice` 校验类型/下标数量；原建议接口的约束校验只比较 `correct_indices`，不求解选项；响应转换逐个下标映射为字符串，不截断；前端直接保留完整数组。以含原始选择题的受控候选重放，矛盾候选从结构化对象到HTTP200完整返回，确认应用缺少语义门禁。**R12没有生成模型原文/转换前的候选，不能确定真实矛盾最初来自生成还是结构化转换；本轮没有凭空归因后端截断或模型根因。**

| 同输入/受控候选 | 修复前实际 | 修复后实际 |
|---|---|---|
| G1公开选择题要求＋原G1四道选择题，候选第3题C仍成立 | HTTP200，trace `b873b423a1fae5eca88d0c2839b98197` | 首次独立复核指出矛盾，完整重生成仍失败则409，trace `69719601745a86e8a5d0a18ca9d41ba4`；原集合/解析未被截断 |
| **完整私密G1原句**（含4选择+1编程）＋同一矛盾候选 | 从基线只读快照运行实际认证接口：200，trace `c33744c7f40244ee8c4491065e333f3c` | 同原句持续失败409，trace `32c74792f6634c26928f6cc6c8ddd3c6`；另一次完整重生成四道一致Python题及编程题成功200，详见 `exact-private-replay-summary.json`，原响应仅private |
| G12完整更正原句＋原G12候选 | 200，trace `d2f7f35188e2b2ac6b63fb590206165d` | 语义仍矛盾409，trace `23203f4ef19eb77ac0424e3c2daa7c83`；另一次完整重生成成功200，trace `09d41e32f7dce12f9457b346acb0a33b` |

修复：新增 `backend/apps/experiments/draft_semantics.py`，独立结构化复核逐题逐项求解、完整覆盖校验、解析一致/歧义校验。复核不接收教师指定集合、历史或生成答案下标，不按目标AB强行修答案。失败最多整份重新生成一次，并再次检查；题干、每个选项、解析复用旧内容的候选不能冒充完整重生成。复核异常/缺项/重复编号/不确定一律拒绝，不返回候选，不持久化；错误文字由应用生成。教师既有内容、未保存内容由独立前后对比验证保留。

取舍：每份选择题候选增加一次模型复核，最坏完整生成/复核各两次，成本与延时增加。语义复核本身仍依赖模型判断，不是任意学科的形式化正确性证明。本轮执行时本地隔离环境没有配置API密钥、地址或模型（历史观测见 `ai-availability.json`）；服务器AI由用户后续确认已配置可用，见 `server-ai-user-confirmation.json`。**本轮所有生成/复核均为受控候选，不声称真实AI稳定性已验收，也不把本地配置情况列为服务器AI阻塞。**

### BUG-R12-02 / P2：合法局部更正被409误拒

先G9原句：

> 生成4道MULTIPLE_CHOICE多选题，每题4个选项。第1题正确答案为A、B。第2题正确答案为A、C。第3题正确答案为B、D。第4题正确答案为A、B、C。每题保留完整教师答案集合和解析。实验指导不得泄露答案集合。

再G10原句：

> 明确调整第2题正确答案为A、D，其余各题要求保持不变。重新生成完整题干、选项、答案和解析，确保选项语义与答案一致，学生指导不能泄露答案集合。

原部署409 trace `1722d6e136262be99b1afa80ede2c614`。本地修复前同原句409、0次生成，trace `69f63fa141882497b80efcb3fa4c5250`；修复后200，trace `2ad76d6ea36e39c2c692ab98c0fad5da`，实际集合 **AB/AD/BD/ABC**，其余各题要求保留。

定位及修改：`draft_constraints.py` 原更正表达式未覆盖“明确调整第2题正确答案为…”；历史与当前要求堆叠后旧AC与新AD冲突。现在独立解析最新要求，按题号及关系覆盖历史同范围旧规则，保留其他题和没有更改的数量约束。有效规则明确传给生成器。局部集合更正不能抹掉历史“至少3正确”等数量限制，全量更正可以覆盖旧逐题集合；当前同轮AC与AD、恰好2且至少3等真矛盾继续拒绝。

证据：`before/test_g10_*.json`、`after/test_g10_*.json`、`test_r12_boundaries.py`；实际浏览器 `browser-local-adjustment.json`：count4，第2题复选框 `[true,false,false,true]`。浏览器接口受控，不是服务器或真实AI复验。

### BUG-R12-03 / P2：明确覆盖4题却追加成8题

G12原句：

> 明确更正：第1题正确答案为A、B；第2题正确答案调整为A、D；第3题正确答案为B、D；第4题正确答案为A、B、C。请以本次更正覆盖之前要求，重新生成4道完整多选题，每题4选项。

原部署HTTP200 trace `2dcb1603ce08dd5dca635bc0abf2ccdf`，表单8题。原组件成功回调无条件拼接数组，代码根因确定；修复前同原句组件测试确实失败，日志 `before-frontend.txt`（其中另一个失败是新测试留下的mock队列污染，已修正，不计产品缺陷）。

修复：建议接口按本轮指令返回 `application_mode=replace/append`；`lab-design.tsx` 和API类型按成功响应完整替换或追加，不再截取部分题目凑50题。失败不改表单；追加超过上限整次不应用。请求发出时保存输入和表单快照，返回前教师继续编辑则保留编辑并提示重新生成，避免迟到响应覆盖未保存内容。

实际本地浏览器：G9→G10仍4题；G12更正后**4题且全部为新版本**，`browser-replacement.json/.txt/.png`。明确追加4题后为8题；随后409仍保留8题及未保存题名/题干/答案勾选/解析/指导，`browser-failure-retention.*`。请求中新增题干后，晚到成功响应没有覆盖编辑，`browser-inflight-retention.*`。HTTP请求/响应和受控trace见 `browser-http.jsonl`。这些是实际Ego Lite读取本次源码的行为结果，未运行完整登录路由或服务器浏览器验收。

## R12仍失败链路：实际修复、边界和未完成

### 无URL研究、目标发现和正文相关性

定位：正文相关性曾用“sort＋HOWTO”作为稳定性证据，目录仅含目标标题也成立；候选链接按布尔相关性排序，且9个旧导航链接可使后发现目标无法入队。

修改 `course_research.py` / `research_evidence.py`：保留搜索线索与正文相关性的区别；正文不把链接标题行/页面标题充当支持内容；按实际标签、摘要主题重合排序后续链接；候选容量以读取上限有界推导为18，仍最多3次查询、5次读取、8次工具调用。没有硬编码目标URL或英文原句，目标URL只存在于测试与证据。目录工具响应可为DISCOVERY_ONLY，不能进入可支持引用的正文集合。

修复前受控目录被RELEVANT且停止，`before/discovery.json`；修复后目录非正文相关、继续读取实际目标链接，`after/discovery.json`。另覆盖目标链接在第9个旧导航后才发现的边界。

**本地真实联网工具**：使用原R12 A/B完整原句，查询由测试给定 `Python sorted stability official documentation`，没有真实AI规划器。`network-smoke.json` / `network-original-prompts.txt` 保存实际结果：无URL路径经 Python首页→下载页→文档入口→HOWTO目录→Sorting Techniques，5次读页，只有目标正文RELEVANT，实际包含稳定性原句；直接URL正文读取成功、搜索NOT_ATTEMPTED。百度实际302后Bing200回退成功；查询与读取预算未放宽。两项均 **NOT_CITED**，因为没有运行最终AI回答，不能写成真实问答CITED/SUPPORTED或服务器研究恢复。初次脚本未初始化Django配置导致搜索异常，保留 `network-smoke.txt` 及修正后的日志，不作为产品故障或成功。

### 普通来源列表最终失败

R12两次被拒候选不可见，**原服务器最终失败根因依然未确认**。本轮没有伪称复现出相同模型候选。已有R9带引号/blockquote＋普通列表的合法候选在基线已通过。

可复现的新应用缺口：无引号的英文原句 `原句 [1]`＋普通`[1] 标题—URL`列表只得到UNVERIFIED；现在按相同正文和编号逐字校验，受控结果SUPPORTED并成功返回CITED（`before/after/plain-source-list.json`、`after/source-list-final-answer.json`）。前缀编号的引号内容也统一提取，保持严格标题/URL匹配。错号[9]、伪造英文原句、错误来源标题/URL、未读正文、未授权课程反例仍拒绝。

新增 `research_answer.py` / `serializers.py` 的最终候选诊断：每次ANSWER记录接受/拒绝、错误类别、引用状态、字符数与SHA-256，不向学生暴露被拒候选正文；后续部署可区分空答复、只给链接、协议外显、无依据引用。R10直接URL状态持久化及纯课程不产生网页状态保持通过。该加固有助后续定位，不能代替R12来源列表服务器失败的最终根因证明。

### 课程/网页混合引用

R12知识库为空、ACTIVE profile knowledge_base_id=null 的前置阻塞原样保留。已发布附件 `01M9AWN47RF6NCWR65XZJ14YVX` / 版本 `01M9AWN47YYT4ZK01TD5N33DE3` 不当作已绑定知识源。本轮未访问或修改共享助手配置。

本地SQLite回归建立隔离课程、授权知识库、ACTIVE来源和INDEXED版本，通过实际消息生成/落库/序列化流程验证合法课程引用、网页引用和混合编号；检索/正文/模型外部I/O为受控。`test_r10_direct_research.py`、`test_web_search.py`、`test_agents.py` 覆盖授权与持久化边界，`test_r9_evidence.py` / `test_r12_research.py` 覆盖错号/伪造/未授权/未读拒绝。**仅为隔离受控通过，服务器课程与混合引用仍待具备合法知识源后验收。**

### workspace 应用状态、重试、去重与诊断

R12服务器trace `3ec4336fee5e41f8053904374d158510`、`3d1eb2d93e688aae551c742cb0b20088` 的外部准备失败未在本机恢复，本轮没有访问Docker、调度、容器、进程、额度或SSH。原任务 `01M9AWBDMSZ2YMDNJFY1FN3K7F` 已交卷，不再用于真实运行。

受控应用复现与修复：

- 重复进入由2次派发降到1次，保留同一个准备trace；FAILED明确重试才生成新trace/PENDING。RUNNING不会被旧进入重置。
- worker行锁内跳过已同步RUNNING和未经明确重试的FAILED，顺序重复消息只ensure/sync一次。脏代码仍能同步；到期处理保持原流程。**SQLite未证明真实并发MySQL行锁，2项相关测试跳过；没有声称分布式exactly-once。**
- 派发异常由只记录回调异常改为可观察FAILED/WORKSPACE_DISPATCH_FAILED；旧回调不能覆盖新重试trace。准备与同步异常继续区分WORKSPACE_PREPARE_FAILED / WORKSPACE_DRAFT_SYNC_FAILED，完整异常只在应用日志关联trace。
- API执行入口增加真实RUNNING门禁，FAILED/PENDING请求409且不创建代码快照；worker在执行前再次检查。没有伪造RUNNING、隐藏异常或直接开启按钮。

文件：`workspace_assessment.py`、`workspace_judge.py`、`workspaces/tasks.py`。前后响应在 `before/after/workspace-*.json`；测试只mock runtime/queue，**无真实执行ID、stdout、超时或最终判题恢复结论**。

## 验证命令与结果

运行时：现有本地Python 3.14.5与依赖、Node/Vite/Vitest；前端依赖junction只复用本机安装目录，没有拷入共享工作区修改。完整命令列在 `verification-commands.md`，实际输出/退出码各自保存。

| 检查 | 实际结果与证据 |
|---|---|
| 后端相关最终回归 | **246 passed, 2 skipped**，退出0，`backend-final.txt` / `backend-command-exit.json`。覆盖R8–R11约束、DRAFT冲突/保留、教师保存重开/发布、学生答案/解析/隐藏数据隔离、真实状态门禁、课程/网页授权及状态持久化。跳过的是需要真实MySQL行锁的并发测试 |
| 语义完整重生成最后收紧后定向检查 | 22 passed，退出0，`semantic-final-after-completeness.txt`；属于最终集合的重叠检查，不与246相加 |
| 完整私密G1原句 | 基线独立1项通过；修复版2项通过，包含持续失败拒绝和完整Python内容重新生成成功；全部受控，原输入/完整响应/日志仅private |
| 前端表单、选择题、延期、学生作答 | 4文件28项通过，退出0，`frontend-final.txt`。含4题覆盖、正常追加、请求失败/请求中编辑保留、容量不能部分应用、完整集合保存 |
| 研究展示回归 | 1文件24项通过，退出0，`frontend-research-regression.txt`；jsdom，非真实服务 |
| 三端及共享包类型检查 | `npm run typecheck`退出0，`typecheck-final.txt` / `frontend-command-exits.json` |
| 前端lint | 修改文件定向lint退出0；**全库npm run lint退出1**：基线已有 `lab-environments.tsx:20:17` react-refresh/only-export-components，文件与基线逐字相同，`baseline-lint-identity.json`。不混入无关修复，也不声称全库lint通过 |
| 后端Ruff、diff | 修改Python及新测试ruff退出0；git diff --check及暂存diff检查退出0；`ruff-check-final.txt`、`static-command-exits.json` |
| 实际浏览器 | 本次源码LabDesignDialog/Ego Lite；原句更正/覆盖、追加、失败保留、请求中编辑保护均核对，4张PNG及DOM/JSON/HTTP日志。接口受控，非服务器/完整三端登录回归 |
| 本地真实网页读取 | 原A/B完整原句；直接读取与有界发现到目标正文，最终引用未执行；查询由测试给定。见前述真实联网边界 |

历史R12服务器的延期、真实发布/判分、管理员激活等结论未改写为本轮执行；本地SQLite和jsdom通过也未替代服务器验收。早期前置测试遗漏幂等键428、外部pytest未选择配置、浏览器harness相对路径错误均在日志保留且已纠正，不计产品缺陷。前端jsdom的scrollTo未实现提示不影响断言。

## 证据与独立交付

- `evidence-manifest.json`：普通完整响应、trace、截图、日志与源码SHA-256；排除依赖、缓存、基线快照及private。`private/evidence-manifest.json`另列敏感本地材料，仅本地保留。
- `exact-private-replay-summary.json`仅导出HTTP状态、trace、模型调用数与输入SHA-256，**不含完整私密原句、隐藏输入、密码、激活码或含码base64**。
- `before/`与`after/`完整JSON响应可交叉核对，不用脚本存在或退出0单独当通过；业务测试随代码提交，浏览器harness/原始日志只留本地outputs。
- `browser-receipt.json`记录实际加载源码哈希、受控接口和浏览器关闭状态。Ego Lite提示有更新，本轮未升级。

## 部署后独立复验步骤

1. 部署负责人自行处理部署。本轮无新迁移；保留R8既有迁移要求，不能假设服务器迁移已完成。核对包含本轮完整修复提交及R8–R11祖先，再保存首末后端健康、自报提交、三端JS/CSS哈希与独立前端构建身份。
2. 新专用实验/任务重放完整G1、G9→G10、G12，使用真实AI，逐题人工核对全部选项真值、完整答案、解析；保存重开、原始指导未经清理发布、学生端私有字段隔离及完整集合判分。持续失败应拒绝且保留所有教师未保存编辑；正常追加仍可追加。
3. 原A无URL让真实AI自行规划查询，要求目标正文、原句、来源编号及实际官网打开核对。搜索成功/目录发现/正文读取/引用支持逐项记录；普通来源列表重放两条完整原句，采集新ANSWER诊断hash/类别，仍失败时不得猜被拒候选。
4. 课程/混合引用先由有权限负责人正常提供合法绑定知识源，再测试课程[1]/网页[2]及错号/伪造/未读/未授权反例。附件已发布不等于RAG可用；本轮不改共享profile。
5. 真实编程必须新专用未交卷任务：准备→重试→真实状态及trace、PENDING/FAILED按钮禁用与API拒绝、重复进入/迟到响应、真实RUNNING后超时→正常→最终判题及隐藏隔离。若继续WORKSPACE_PREPARE_FAILED，按trace交外部负责人，本轮本地mock不作为恢复。
6. 使用实际MySQL补并发/worker重投递检查；复核原DRAFT/延期/学生恢复边界。全库既存lint问题另行处理，不影响本轮代码的定向lint结论。

**交付状态：本地授权修复及独立交接完成，待部署后验收。服务器研究最终回答、真实AI语义稳定性、课程知识源前置及真实workspace运行未获本轮恢复证明。**
