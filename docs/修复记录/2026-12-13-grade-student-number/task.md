# 执行任务

1. 修改 backend/apps/analytics/class_grade_views.py：批量读取学号，在两种学生成绩记录中增加学号列。验证导出内容与 ID、成绩逐列对应。
2. 更新 backend/apps/analytics/tests/test_class_grades.py：使用真实账号查询验证学号和空学号，按表头检查列值，保留单选、多选、全部实验筛选断言。
3. 运行 analytics 测试及改动文件 Ruff 检查，检查差异，并更新 checklist.md。
