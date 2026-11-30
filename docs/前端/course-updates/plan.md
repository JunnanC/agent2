# 方案

CourseDetail 使用现有 Modal 与 Markdown 展示公告、事件正文，并将当前课程任务加入日历。task-format 提供实验目的地址计算函数，按答题可用性、阻塞与开放窗口选择答题页或任务详情。CalendarEvent 类型补充服务端已有的 description。create_course 通过固定长度常量生成随机码，数据库唯一约束与原有重试负责碰撞保护，不改历史记录及教务代码。

复制课程的自动课程码同样使用共享 generate_course_code，并在保存点中进行唯一冲突重试；复制任务重执行沿用已完成结果。手工指定课程码保持原有行为。
