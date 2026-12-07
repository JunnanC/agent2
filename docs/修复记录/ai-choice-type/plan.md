# 实施方案

- `DraftChoice` 使用必填 `task_type`（`SINGLE_CHOICE` / `MULTIPLE_CHOICE`）和 `correct_indices` 数组替代单一 `correct_index`。
- Pydantic 模型校验单选恰好一个答案、多选至少两个、答案不重复且在选项范围内、选项非空。
- AI 系统提示明确 choice_count 包含两类选择题，要求题型、答案和解析一致，并遵循当前教师要求及历史上下文。
- 生成接口按模型题型返回所有正确选项，不再固定单选。前端及保存发布数据格式已支持两类选择题，无需更改 API 入参、数据库或 UI。
- 通过模型边界测试、生成到保存发布的接口测试、前端多选编辑测试验证。
