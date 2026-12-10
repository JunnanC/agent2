> 原修复阶段存档。当前 PR 分支验证结果与交付范围以 [README.md](README.md) 为准。

# R14 部署后问题修复交接（2026-12-10）

本轮完成代码修复和本地针对性回归，**未部署，不能据此认定线上已修复或功能已验收**。工作区改动未提交、未推送、未创建 PR。没有执行迁移、修改 Docker、运行资源、课程知识库或共享助手配置。

## 基线与已有工作保护

开始时 HEAD 为 `11e19683d25df59b6f89bd2d40b2cf5ca6f6cef3`，是线上自报 `4e76ec169cc7e1a538f203edab80b71b4ded1851` 的祖先。历史首末健康证据三端自报一致，资产正文 hash 一致；前端独立构建提交仍 UNKNOWN。这是历史证据核对，本轮未访问线上业务接口。

仓库及祖先目录没有磁盘 AGENTS.md，采用用户提供的 AGENTS 指令；读取后端开发、前端联调规范和 mew-spec 技能，并在本目录形成 spec/plan/task/checklist。用户已授权直接修复，没有再要求审批。

已有 8 个 tracked 文件的未提交修改已保存到 `private/preexisting.patch` 和逐文件快照。为在当前旧 HEAD 上验证部署后缺陷，将线上相关 backend/frontend 基线源码提取到工作区，以三方合并处理已有改动；4 个冲突文件逐项整合。教师表单、API 客户端原有编辑保护保留。所有其他未跟踪成果、两份旧交接报告原样保留。`baseline-integration.json` 记录自动整合的初始结果（CONFLICT_LEFT_UNCHANGED 表示随后人工整合前的状态）。`workspace-final-inventory.json` 和私有修复补丁用于区分继承线上基线、本轮修复及原有修改。没有 reset、checkout 覆盖、stash 或切换分支。未重新导入其他历史 outputs。

## 1. 学生答案隐私（优先修复）

历史证据：trace `6c48b13c556ee75e513329b361ebb70f`；当时未交卷、未发布成绩、延期后仍可编辑，AI 解析返回且页面展示私有解题内容。已核对对应表单状态、响应与截图，正文仍只在历史 private/。

代码根因：`assessment_explanation` 授权任务和题目后直接调用 `explain_question`，未应用答案公开策略；`assessment_data` 又无条件返回 `ai_explanation_available=true`。解析函数将教师答案/解析、编程参考解传入模型；缓存读取前也没有公开门禁。旧测试明确允许该行为。

修改：页面、基础答案、review-code 与 AI 解析共用 `visible_sections`。独立实验以 `grades_published_at` 为公开条件；旧模板流程保留既有截止/成绩释放规则，同时纳入个人有效截止和补做截止。AI 门禁位于读取 marking_spec、参考源代码和缓存之前；跨用户仍经 task/question 归属授权。作答期间不开放 AI 解析，因此没有将教师答案输入“提示模型”的旁路。答案发布后合法解释及参考代码继续可用，隐藏用例不进入解释输入或公开运行结果。

前端所有解析入口均遵守服务端可用标记；缺失标记安全禁用。权限撤回时隐藏已缓存和迟到结果，不把旧解析继续展示在恢复编辑页面。

验证：`test_r14_postdeploy.py` 覆盖未交卷、已交卷未发布、延期恢复、已发布、撤回后缓存保护、另一真实测试用户 404、教师门户 403、私有编程输入未读取；`answer-explanation.test.tsx` 覆盖禁用和权限撤回后的迟到响应。此处“另一用户”为本地数据库账号，非线上第二会话。旧解释测试更新为发布后验证，旧模板截止/补做测试验证截止前拒绝。

## 2. 真实 AI 生成契约

历史证据：G10 trace `4609238dd30fca9b24406668ff759cf9`，replace `e1f7fe3de3ba58eb2f12a54264a5b401`，默认数量追加 `e80135214fcfed6b2a6358aa875a3399`，否定顺序 B `462d016887eb48280148791547f44466`。拒绝候选正文不可见，不能判定上述每一次拒绝究竟由模型或校验触发。

可复现的应用问题与修改：

- 局部更新原识别要求“其余”紧邻“不变”，不识别真实输入中的完整题号列表。现在先决定 update/replace/append，再明确题型、数量、选项数和有效答案规则，发送 `generation_contract`。update 仅返回目标题完整候选及 target_index，前端只替换该位置，其他题目保持。全套更正且无 existing_questions 的历史接口保留完整 replace 行为。
- 历史规则原来拼接解析，局部投影也可能同时保留已被覆盖的全局答案。现在按轮次应用最新有效规则，局部只覆盖对应作用域，数量关系保留；replace 建立全新完整题集，旧逐题答案不再混入。当前轮真矛盾仍前置拒绝。
- 否定示例与实际要求独立解析；兼容真实输入的“正确答案A、B”“答案均A、B，C、D错误”，不把后半错误集合算成正确项。“主题改为……”不再被当作答案更正；同轮更正仍有专门约束规则。
- **统一数量规则**：自然语言明确新增/替换数量优先于 choice_count 默认值及页面数量字段；纯选择或纯编程按明确数量生成。混合题型总数与拆分字段冲突时前置拒绝，不猜测分配。无明确数量时使用字段；追加后总数不得超过 50。省略 choice_count 和浏览器字段 5 的追加 4 均生成恰好 4。
- 每个候选验证数量、逐题题型、选项数、完整答案集合，再由不包含目标答案集合的独立语义审查逐题逐选项判定题干、选项和解析。失败整份重新生成一次；仍不合格整体 409。不修改 correct_indices、不截断候选。原再生成校验“复用任何一个选项即拒绝”过强，现拒绝保留原题干和全部选项的答案补丁，最终仍必须通过全部语义审查。

验证：G1 语义、G9/G10、更正/否定/数量关系/真矛盾/超过50前置零模型调用、完整重新生成和失败关闭的既有 R9–R12 与新 R14 用例均在相关回归中执行。另从历史 private/ 原样提取 6 条实际请求，**只替换模型候选和语义审查为明确受控数据**，6 条均本地 HTTP200；不是调用真实模型，也不是证明历史候选有效。原请求、候选响应及结果仅在本目录 private/。教师草稿412、失败/迟到结果保留编辑的现有前端回归通过。

## 3. 官方目标发现与正常引用

历史链路：无 URL trace `ef41ec3084ed9e5bd90823db313d6a87` 搜索成功，却把读取预算用在首页/下载页/重复文档入口；直接 URL trace `5314febd7c8508d3645d8ec0f6265a1c` 原文已读且相关，最终引用被拒。候选 hash 已保存但正文 UNKNOWN，不能声称这两份真实回答被误拒。

代码与受控复现：中文查询的英文改写丢失稳定排序主题；发现评分把“Python”通用词与具体主题混合，并允许模型在强制读取阶段重复读主页/忽略目标。现改写保留 sort/stable，Python 查询可产生官方站点限定检索；按主题、文档导航和实际发现链接排序，强制读取阶段选择最高优先级未读链接，不发明 URL。首页→文档→HOWTO→目标正文的受控链在4次读取内到达目标。

引用误拒代码缺陷：非锚定编号正则把段中编号后续解释当成整段原文；来源元数据不兼容 Markdown 链接/强调。现在区分行首原句、行中引用和来源列表，支持 `[编号] 标题 — URL`、Markdown 链接、强调、普通编号列表；真实引句仍逐字匹配对应已读正文，元数据标题/URL必须一致。错误编号、伪造原句、伪造标题/URL、未读正文和未授权课程材料反例保留拒绝。最终回答验证前不流出候选，diagnostics/hash/状态持久化路径保留。

本地研究测试包含受控网页、受控模型及 SQLite 持久化；本轮未进行真实网络搜索和真实模型生成。ACTIVE profile 未绑定知识库且课程 KB 为空的历史前置仍是 **PRECONDITION_BLOCKED**；未改共享配置。课程引用受控授权反例通过不代表真实混合来源验收通过。

## 4. workspace 准备、运行门禁与代次

历史 trace `67cbf985293b06cdb4e630354afbc2df` 仅能定位到 `workspace_runtime` / `_executor` / `runtime.ensure` 范围：原 `WORKSPACE_PREPARE_FAILED` 将适配器/镜像解析、Docker client、volume/container 创建启动归为一个阶段。现有证据没有 worker 异常栈、引擎错误或镜像结果，**不能确定真实失败根因，也不能宣称已恢复真实运行**。

应用可修部分已完成：准备派发带 preparation_trace_id，worker 在任何运行时操作前比较当前代次；旧无 token 消息不能操作新 trace。FAILED 重试或延期新代次先将旧未完成 AssessmentRun 终结为 WORKSPACE_GENERATION_CHANGED 并撤销 lease，旧 FINAL/SELF_TEST 完成回调均无法更新新轮结果。重复进入保留真实 RUNNING；派发重复由行锁和已有 trace 去重。运行 admission 与 worker 二次状态门禁保留，拒绝时不创建 AssessmentRun、代码快照、不读对象存储、不启动 runtime。

诊断分为 executor、容器 lookup、volume create、container create/start、draft sync；原异常链和日志保留，公开仅给安全错误码和 trace，没有吞异常或伪造 RUNNING。新修复无 schema 变更；workspaces 0010 是提取线上已有诊断字段的源码，未执行迁移。

受控验证：PENDING/FAILED × self-test/final-run 直接 API409，零记录/快照/队列调用；旧准备消息、新重试去重、旧 attempt 回调、worker 无存储/runtime 调用、重复 RUNNING、分阶段异常保留均通过。runtime/queue 均为显式替身；SQLite 不证明 MySQL 锁并发。

具体外部阻塞：需运行环境拥有者提供上述 trace 对应的 Celery worker 异常栈（含 cause）、适配器解析与镜像解析阶段结果、Docker Engine volume/container create/start 的错误响应和时间。本轮没有这些可观测条件，不修改引擎、资源、镜像或共享环境来试错。真实 RUNNING、自测/最终评测、超时、attempt 耗时仍待独立环境验证。

## 5. 验证结果和限制

命令、退出码、耗时见 `verification-commands.md`、逐项 receipt，原始输出均在 private/；早期失败日志保留，最终日志未替代历史线上证据。

- 后端相关回归：468 passed，3 skipped（真实 MySQL 行锁要求）；包括 experiments/agents/workspaces/reports/labtemplates。
- 历史原请求受控重放：1 个测试逐条覆盖6条原请求，全部 HTTP200；单列，不并入468计数。
- 前端：70 文件、358 tests passed（jsdom/mock API）；三端类型检查、三端生产构建通过。没有执行新真实浏览器 E2E。
- Django check、迁移源码漂移 dry-run、后端全仓 ruff、本次14个后端文件类型检查、前端所有改动 TS/TSX 文件 lint、git diff --check 通过。
- 后端全仓 mypy **未通过**；前端全仓 lint **未通过**。全仓输出与本次改动范围检查独立保存。前端9项是两个既有 `.tmp/bug-review.tsx` 中 any 和既有 lab-environments.tsx 的 Fast Refresh 导出问题，没有删除其他任务文件来凑通过。后端全仓剩余错误以最终 receipt/log 为准；不冒充全仓类型通过。

既有四种多选判分、提交幂等、草稿412、生成期间编辑、延期拒绝/重复审批/到期恢复、报告发布状态、环境名边界的相关后端和前端测试随套件执行。真实线上历史 PASS 保留为历史 PASS；三宽度真实布局、本轮线上新提交和真实资源运行没有重新执行。

完整103项历史场景、独立本地验证列和未来复验项见累计清单。线上总体结论仍是历史 **NOT ACCEPTED**，待授权部署后的真实独立回归。此交接不请求或执行部署。
