# 独立回归修复交接

分支：`codex/regression-eight-repairs-20261211`。基线：`42f07c5c079ca623dd350419b7a4c97d4cd66aa4`。

已完成可审查代码和本地验证；未部署、未推送、未创建PR、未合并。线上仍运行基线，前端提交UNKNOWN，不能宣称线上已修复或整体验收通过。

| 问题 | 本次代码与验证 | 尚缺真实对应证明 |
|---|---|---|
| BUG-02 | PASS：原G1错误与追加int/0b遗漏正确项由独立执行事实拒绝；“教师答案必须”及固定选项不能被改写接受 | PRECONDITION_BLOCKED：通用语义与真实AI原文重放，缺独立提供方配置；不承诺任意新题语义正确 |
| BUG-07 | PASS：普通/Markdown/编号/强调/列表/无末尾来源的21种完整回答受控验证，伪造引用继续拒绝；显示标记解析修复 | PRECONDITION_BLOCKED：真实8个原文未取得独立AI配置，历史被拒候选不可见，不能断言已定位历史根因 |
| BUG-08 | PASS：显式空数组400，省略字段全班；部分/重复/非法/跨课/越权、幂等和3类原状态的新任务隔离；补做接口409及表单移除，历史保留 | PRECONDITION_BLOCKED：新代码部署后的真实完整选择/报告链与编程runtime |
| BUG-09 | PASS：来源登录授权贯穿后台生成/缓存/SSE；失效仅session-ended、停止旧正文；前端丢弃迟到事件；新登录幂等回放隔离 | PRECONDITION_BLOCKED：真实部署管理员撤销流与12小时自然过期；已发出的提供方计算不能承诺取消 |
| BUG-10 | PASS：逐字最少3个加ABC示例，在受控API接受3和4个完整正确项；重建传递数量规则，真矛盾前置拒绝 | PRECONDITION_BLOCKED：原409语义阶段候选不可见，原解析器已提取minimum；实际失败根因和解除尚未证明 |
| BUG-11 | PASS：完整分页契约与客户端全量读取；本地HTTP35条中文含来源诊断，12页声明/实收逐页相等；消息代理路径关闭缓冲 | PRECONDITION_BLOCKED：原255517/206127截断具体层及真实代理复验，缺只读日志/禁止部署 |
| BUG-12 | PASS：PENDING去重、task行锁及MySQL兼容生成列唯一槽，同key重试/不同key/新理由/拒绝/批准/重复审批与两端列表 | PRECONDITION_BLOCKED：2项新增真实MySQL并发测试跳过；旧重复PENDING需授权保留历史处理，迁移遇重复明确停止 |
| BUG-13 | PASS：原始ISO秒/微秒/时区精确保留，实际编辑才转换；G10/两追加/50题及真实Chromium受控50题保存通过 | PRECONDITION_BLOCKED：未部署后的线上保存重开 |

最终代码完整后端 **972 PASS / 5 PRECONDITION_BLOCKED**，5项仅真实MySQL；前端 **380 PASS / 71文件**。三端build、typecheck、e2e types、ESLint、ruff、Django check及迁移漂移检查PASS。mypy FAIL：458错误/57文件，与基线逐条忽略行号移动比较无新增/删除诊断；未禁用或批量忽略检查。构建仅有既有chunk大小提示。

独立真实Chromium使用本地受控API验证3项，非线上管理员撤销；本地HTTP真实字节读取与SQLite受控业务、真实AI/runtime/MySQL统计分开。真实提供方原文重放的12项全部PRECONDITION_BLOCKED，配置预检阶段、0次模型调用。BUG-06容量PENDING、KB为空/未绑定、真实研究超时、内部遥测、合法答案权限转换及自然登录过期继续保留阻塞。旧补做二次整体提交/上限验收取消，不计FAIL。

原8组有效问题没有任何一组被本轮真实部署验收关闭。原37条FAIL中仅本地ESLint1条转PASS；当前跨范围未关闭记录为 **36条：线上35条重叠记录 + mypy1条**，不等于36个独立bug。8组中5组完成代码及对应本地边界验证，BUG-02为原反例修复，BUG-07/10为契约加固及受控验证，真实AI失败解除尚未证明。

完整新证据目录：`C:/Users/GAN45/agent2/outputs/regression-fixes-20261211-191824/`。目录内的handoff-findings.md、defect-index.json、execution-index.json、coverage-audit.json、cumulative-acceptance-checklist.md、verification-summary.json和verification-commands.md提供逐项状态、命令、退出码、数量、跳过原因与日志。历史记录保留原观察范围，不能当作本分支新PASS。

详细契约、迁移约束与行为边界见[contracts-and-migration.md](contracts-and-migration.md)。0017迁移不自动解决历史重复；部署审批前需独立MySQL验证。共享工作区tracked及非忽略untracked字节核对相同，历史最新封存1073项哈希无新增差异，原较早66项差异事件仍明确未解决；旧SHA清单未修改。旧runner硬编码路径审查保留，本轮未运行旧runner。
