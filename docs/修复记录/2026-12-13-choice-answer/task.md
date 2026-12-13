# 实施任务

1. 记录现有选择题页面截图与相关文件基线，保留共享工作区既有改动。验证：可比较本轮修改前后。
2. 调整 `frontend/apps/student-web/src/pages/assessment.tsx` 的选择题结构与展示条件。验证：题目连续显示、无指导与解析，保存和提交仍可用。
3. 调整 `frontend/apps/student-web/src/pages/assessment.css` 的选择题样式。验证：1440、768、390px 均单列，无页面横向溢出和题区独立滚动。
4. 更新 `frontend/apps/student-web/src/pages/assessment.test.tsx` 的行为回归。验证：单选、多选、草稿恢复、保存失败重试、提交与发布后解析通过。
5. 运行针对性测试、类型检查、构建及浏览器操作，记录实际结果。验证：按 checklist 逐项核对。
