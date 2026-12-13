# 实现方案

- 答题页继续通过 switchView 刷新草稿，再导航 /experiments。
- 抽取 TaskExtension 列表行组件，复用 taskApi.extensions/requestExtension 和 keys.taskExtension，弹窗承载表单与审核记录，避免列表过密。
- 用 submitted_at、任务状态及 allowed_actions 判断申请资格；记录查询仅在弹窗打开时执行，待审核时关闭表单。
- TaskDetail 删除延期相关查询、状态和表单，保留只读答卷功能。
- 后端申请接口与 allowed_actions 共同阻止已整体提交任务申请，拒绝并发重复申请以及无效截止日期。
- 使用现有组件测试覆盖迁移前后的行为，执行学生端构建、类型检查及相关后端回归。
