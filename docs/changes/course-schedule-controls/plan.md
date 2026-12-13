# 技术设计

- 复用 CourseScheduleSettings 新增表单，顶部按钮控制展开，表单置于列表上方，打开后聚焦星期。
- ScheduleWeeksRow 增加删除确认状态与 mutation，使用现有 ConfirmDialog；保存与删除互斥，删除失败在确认窗展示错误与重新读取入口。
- timetableApi.deleteCourseSchedule(courseId, scheduleId, rowVersion) 使用现有单时段 URL 的 DELETE 方法并传 If-Match。
- 删除服务在事务内锁定课程与时段，复用 require_owner、课程状态判断和 compare_and_swap，通过 deleted_at 软删除并记审计。deletion_key 活跃时为空，删除后设为 public_id，加入唯一约束以兼容 MySQL 并允许重新添加相同时段。课表与导入仅匹配未删除时段，保留课程、学生和排课历史。
- 成功后从课程课表缓存移除时段，失效教师总课表缓存；学生读取共享 CourseSchedule，自然同步。
- 界面保持现有配色、字体、栅格；行末放删除动作，按钮在窄屏换行，新增入口在列表前可见。
