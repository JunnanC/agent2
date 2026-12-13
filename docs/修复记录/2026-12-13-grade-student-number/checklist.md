# 验收清单

- [x] 学生汇总保留学生 ID 和姓名，且新增学号与账号匹配（数据库账号查询和 CSV 回归断言通过）。
- [x] 实验明细新增同一学生的学号，保留原有 ID、状态和成绩（逐行匹配回归断言通过）。
- [x] 未填写学号时导出空值；字符串学号保留原值（空值与 20 位含前导零学号的 CSV 原文断言通过；Excel 自身的自动数字格式不在此断言范围内）。
- [x] 单个、多个、全部实验的筛选和成绩统计正确（`python -m pytest apps/analytics/tests -q --tb=short`：14 passed in 57.80s）。
- [x] 改动文件 Ruff 检查和 diff 检查通过（`python -m ruff check apps/analytics/class_grade_views.py apps/analytics/tests/test_class_grades.py`：All checks passed；`git diff --check` 通过）。

实现仅涉及本地代码，未部署。批量账号查询在各筛选场景中均断言为一次数据库查询。
