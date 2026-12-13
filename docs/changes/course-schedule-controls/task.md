# 实现任务

1. 为 models.py 添加排课软删除字段和兼容 MySQL 的唯一约束，生成迁移；为 timetable_services.py、timetable_views.py 和 api-client/src/index.ts 添加版本保护的删除链路，验证 API 测试。
2. 修改 course-schedule-settings.tsx 与 teacher-b.css：顶部新增入口、可取消表单、单行删除确认、错误与处理中状态，验证组件测试。
3. 更新导入和课表查询以筛除已删除时段，同步 OpenAPI 与生成类型；补充课程 API、导入与组件测试：删除同步、权限、所属课程、状态、过期版本、取消、失败保留和重新导入，验证相关测试及类型检查。
4. 构建教师端，在浏览器检查桌面、平板、手机布局和新增删除操作，记录真实验证结果。
