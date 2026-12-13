# 任务

1. 新建 components/task-extension.tsx 并接入 pages/experiments.tsx；验证申请、历史、错误、重复请求和提交状态。
2. 删除 pages/task-detail.tsx 的延期 UI；修改 pages/assessment.tsx 的返回地址与文本；验证只读答卷与离页保存。
3. 检查 services.py 的延期资格与写入；验证未提交截止任务申请及已提交/待审核任务拒绝。
4. 迁移延期测试到实验列表，补充关键边界；执行 Vitest、TypeScript、学生端构建和相关 Django 测试。
5. 浏览器检查列表、延期弹窗和返回导航，记录实际验证结果。
