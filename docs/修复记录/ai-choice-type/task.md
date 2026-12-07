# 修复任务

1. 修改 `backend/apps/agents/lab_agent.py` 的选择题结构和校验；增加非法答案组合的参数化测试。
2. 修改 `backend/apps/experiments/design_views.py` 的提示和结果映射；增加多选加编程题、混合选择题保存发布回归。
3. 在现有教师实验草稿组件测试中验证多选题展示和复选答案保留。
4. 运行相关 pytest、Vitest、Ruff 与 diff 检查，记录实际验收结果。

依赖：1 → 2 → 3 → 4。
