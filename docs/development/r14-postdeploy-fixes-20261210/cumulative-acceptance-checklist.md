# 更新后的累计验收清单

历史线上103项结果逐项保留。当前修复未部署，所有线上结果均未在本轮重测；本地列不覆盖历史状态。

| ID | 场景 | 历史线上 | 本地验证边界 | 部署后要求 |
|---|---|---|---|---|
|D-TEACHING|教师首末健康/提交/trace|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|D-LEARNING|学生首末健康/提交/trace|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|D-ADMIN|管理首末健康/提交/trace|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|D-ASSETS|三端所有实际JS/CSS、状态和正文SHA-256|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|D-LIVE-ANCESTRY|当前部署包含R14修复及父提交|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|G1-REPLAY|R12/R13 G1原输入真实重放|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|G1-STABLE|Python稳定排序逐选项语义|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|G1-MULTIKEY|多关键字排序逐选项语义|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|G1-TWOPASS|两趟稳定排序逐选项语义|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|G9|四题基线AB/AC/BD/ABC|PASS|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|G10|仅第2题更正AD|FAIL|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|REPLACE|明确覆盖为4题|FAIL|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|REPLACE-FAIL|replace失败保留|PASS|前端mock API/异步编辑保护回归通过|按原场景完整复验，不沿用本地结果|
|APPEND|4题基线明确追加4题|PASS|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|APPEND-CONTRACT|追加题型/选项/集合契约|PASS|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|APPEND-50|追加超过50题|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|COUNT-MISMATCH|候选生成数量不符|FAIL|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|TYPE-MISMATCH|候选生成题型不符|PRECONDITION_BLOCKED|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|TRUE-CONFLICT|互相矛盾答案数量|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|INFLIGHT-SUCCESS|真实请求期间并发编辑|PASS|前端mock API/异步编辑保护回归通过|按原场景完整复验，不沿用本地结果|
|FAILURE-RETENTION|真实失败保留全部编辑|PASS|前端mock API/异步编辑保护回归通过|按原场景完整复验，不沿用本地结果|
|DRAFT-REOPEN|保存草稿并重开|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|W-NEW|全新R14隔离任务与专用学生链|PASS|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-FAILED-OBS|真实FAILED状态/诊断|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-FAILED-UI|FAILED页面门禁|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-FAILED-SELF|FAILED直接自测接口|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-FAILED-FINAL|FAILED直接最终运行接口|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-FAILED-NORECORD|FAILED无副作用|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-PENDING-OBS|真实PENDING状态/trace|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-PENDING-UI|PENDING页面门禁|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-PENDING-SELF|PENDING直接自测接口|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-PENDING-FINAL|PENDING直接最终运行接口|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-PENDING-NORECORD|PENDING无副作用|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RUNNING-OBS|服务真实RUNNING|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RUNNING-SELF|RUNNING正常自测|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RUNNING-FINAL|RUNNING正常最终运行|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RUN-FAIL|真实运行失败|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RUN-RETRY|可重试运行失败与重试|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-WORKER-GATE|worker二次门禁|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-WORKER-NOIO|worker不读存储/不启runtime|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-OLD-ATTEMPT|旧attempt不覆盖新trace/状态|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RETRY-TRACE|FAILED明确重试新准备trace|PASS|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-RETRY-DEDUP|相同重试重复进入去重|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-OLD-TRACE|旧trace回调保护|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|W-REOPEN-RUNNING|重复打开页面保留RUNNING|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-ENTER|进入本轮全新隔离实验|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-MC-FULL|多选全对|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-MC-MISSING|多选漏选|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-MC-EXTRA|多选额外错误项|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-MC-BLANK|多选空白|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-CODE-SELF|编程可运行与自测|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-CODE-FINAL|编程最终提交|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-CODE-WRONG|编程错误输出|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-CODE-RIGHT|编程正确输出|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-VERSIONS|提交版本/重复提交/重试|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-REVIEW|教师评阅状态|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-PRIVACY-PAGE|学生页面隐私|FAIL|本地API权限矩阵/DOM状态通过；非线上第二会话|按原场景完整复验，不沿用本地结果|
|S-PRIVACY-API|学生assessment/运行/流API隐私|FAIL|本地API权限矩阵/DOM状态通过；非线上第二会话|按原场景完整复验，不沿用本地结果|
|S-GRADES|教师最终判分与学生两端|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|S-CODE-RESTORE|代码自动保存/刷新恢复|PASS|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-TIMEOUT-1|第一次真实无限循环超时|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-TIMEOUT-2|第二次真实无限循环超时|PRECONDITION_BLOCKED|未单独执行；保留历史证据|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-AUTH|授权和账号隔离|PASS|本地API权限矩阵/DOM状态通过；非线上第二会话|按原场景完整复验，不沿用本地结果|
|R-NOURL|无URL搜索Python官方sorted稳定性|FAIL|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-DIRECT-APP|助手指定官方URL正文读取|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-SOURCE-LIST|官方原句+普通来源列表|FAIL|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-WRONG-ID|错误引用编号|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-FORGED|伪造原句|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-UNREAD|未读取正文引用|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-UNAUTHORIZED|未授权课程资料引用|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-KB|读取课程knowledge base|PASS|PRECONDITION_BLOCKED：未改KB/profile|由配置拥有者合法提供已授权KB前置；未满足保持阻塞|
|R-PROFILE|读取ACTIVE profile|PASS|PRECONDITION_BLOCKED：未改KB/profile|由配置拥有者合法提供已授权KB前置；未满足保持阻塞|
|R-MIXED|课程+网页混合引用与授权|PRECONDITION_BLOCKED|PRECONDITION_BLOCKED：未改KB/profile|由配置拥有者合法提供已授权KB前置；未满足保持阻塞|
|R-PERSIST|URL研究状态落库/刷新持久化|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-DIAGNOSTICS|研究诊断/候选hash/接受类别|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-IRRELEVANT|下载页/首页/目录/无关教程|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-LIMITS|查询改写/发现/读取调用边界|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-ERRORS|零结果/认证/超时/解析/部分读取|PRECONDITION_BLOCKED|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|R-DSML|协议和诊断不外显|PASS|研究套件受控网页/模型/持久化测试；非真实搜索AI|按原场景完整复验，不沿用本地结果|
|C-COUNT|至少/至多/恰好答案数量关系|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|C-NEGATION-A|否定示例在前实际AC在后|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|C-NEGATION-B|实际AC在前否定示例在后|FAIL|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|C-MIN-EXAMPLE|至少3个例如ABC|PASS|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|C-PRIVATE-PROMPT|完整教师答案/解析句合法提示|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-DRAFT-412|双页同版本DRAFT A/B并发保存|PASS|前端mock API/异步编辑保护回归通过|按原场景完整复验，不沿用本地结果|
|C-EXT-ENTRY|延期教师两入口/单列表/筛选/表单|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-EXT-UI|延期1440/768/390长姓名/理由/实验名|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-EXT-REJECT|延期拒绝不改有效截止|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-EXT-RACE|延期双页审批409单决定|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-EXPIRE|新隔离实验自然到期只读|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-REPORT|已发布报告状态标签|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-ENV120|环境名称恰好120字|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|C-ENV121|环境名称121字API绕过|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|H-ADMIN-IMPORT|管理导入/错误行号/文件内重复|NOT_EXECUTED|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|H-ACTIVATION|激活文件下载及正确激活登录|NOT_EXECUTED|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|R-OFFICIAL-BROWSER|真实浏览器打开官方Sorting Techniques并核对原句|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|META-ANCESTRY|旧快照提交的只读Git祖先核对|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|META-HISTORY|R8–R14交接和累计清单读取|PASS|未单独执行；保留历史证据|按原场景完整复验，不沿用本地结果|
|APPEND-DEFAULT5|APPEND-DEFAULT5|FAIL|本地受控原请求重放200；非真实AI|按原场景完整复验，不沿用本地结果|
|G-PREFLIGHT-NOAI|G-PREFLIGHT-NOAI|PRECONDITION_BLOCKED|生成/盲审/前置校验受控测试通过；非真实AI|按原场景完整复验，不沿用本地结果|
|W-PENDING-EXACT-STATE|W-PENDING-EXACT-STATE|PRECONDITION_BLOCKED|本地隔离状态/queue/runtime替身门禁回归通过；非真实运行|先提供准备异常链并取得真实RUNNING；验证run/attempt/存储副作用|
|S-PRIVACY-BASE|S-PRIVACY-BASE|PASS|本地API权限矩阵/DOM状态通过；非线上第二会话|按原场景完整复验，不沿用本地结果|
|S-CROSS-ACCOUNT|S-CROSS-ACCOUNT|PRECONDITION_BLOCKED|本地API权限矩阵/DOM状态通过；非线上第二会话|按原场景完整复验，不沿用本地结果|
