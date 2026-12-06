# 实施任务

1. 修改 timetable_serializers.py / timetable_services.py / timetable_views.py / urls.py：验证周次、负责人鉴权、版本检查、时段更新与审计。验证：课程 API 测试。
2. 修改 api-client 类型与接口并更新 OpenAPI：读取编辑权限及保存时段。验证：TypeScript 检查。
3. 新建 course-schedule-settings.tsx，在 course-layout.tsx 接入教学班管理，追加局部响应式样式。验证：交互测试、浏览器桌面与手机检查。
4. 更新学生课表刷新配置。验证：学生周次单双周筛选回归。
5. 运行相关前后端测试、lint、教师端构建，记录实际结果。
