# 验收清单

- [x] 单选恰好一个答案，多选至少两个，拒绝重复、越界、空答案和空白选项（模型参数化测试）。
- [x] 同一次请求生成多选与编程题，并保留完整答案和解析（接口测试）。
- [x] 混合单选、多选生成后可保存、发布，学生收到正确题型（接口流程测试）。
- [x] 教师界面显示多选题及多个勾选项，并支持继续编辑（Vitest）。
- [x] 原有直接实验和 AI 隐私保护测试通过（pytest）。
- [x] 修改文件的 Ruff、ESLint 与 Git 空白检查通过。

## 实际验证（2026-12-07）
- 后端：`python -m pytest apps/agents/tests/test_lab_agent.py apps/experiments/tests/test_direct_experiment.py -q`，24 项通过。
- 前端：`npm test -- apps/teacher-web/src/components/lab-design.test.tsx`，8 项通过。
- 对变更的 Python 文件运行 Ruff、对前端测试文件运行 ESLint 均通过；`git diff --check` 无空白错误。

测试使用受控模型响应验证应用链路；不等同于对外部模型生成内容质量或线上部署的验收。
