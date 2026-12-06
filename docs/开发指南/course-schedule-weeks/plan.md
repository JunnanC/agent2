# 实现设计

- 后端：CourseSchedule 已有 public_id 与 row_version。课程课表 GET 增加 can_edit、时段身份与版本；PUT /teaching/courses/{course_id}/timetable/{schedule_id} 仅修改 week_start/week_end/week_parity，If-Match 保护并发，按课程锁串行化与已有导入兼容。负责人授权，拒绝关闭/归档课程，记录审计；唯一键冲突返回业务错误并回滚。
- 前端：CourseScheduleSettings 复用 TeacherDialog、现有表单与字体颜色，每行独立保存及错误提示；课程教学班管理添加上课时间入口。保存响应更新时段版本并失效全部教师课表查询。
- 学生端：useStudentTimetable 焦点返回及每 30 秒刷新，既有日历筛选函数继续使用服务端周次、单双周。
- 数据契约：API client 声明 CourseTimetableData / CourseScheduleWeeks；OpenAPI 与生成类型同步更新。不需要数据库迁移。
- 界面问题：这个上课时段在哪些教学周上课？采用已有教师界面排版、每时段三项控件与一项保存动作；周次摘要为数据本身，无新仪表指标。
