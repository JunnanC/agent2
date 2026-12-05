# 学生文件建号 Plan

## 架构与数据流
Console 学生页接入 StudentImport → platformApi.importStudentFile 使用 FormData 上传 file、initial_password → 输入序列化器将文件规范为 CSV → 原有幂等响应 → import_students 逐行事务建号 → 结果列表并刷新管理页查询。

## 接口与模块
- 保留 POST /platform/student-imports JSON csv；新增可选 file（二选一）及 initial_password。
- import_students(csv_payload, context, initial_password=None)：规范中文表头；两列模式必须有统一密码；四列模式继续使用各行密码及邮箱。
- 学号规范化沿用现有规则，内部邮箱采用随机 UUID@students.invalid；先校验姓名及学号再调用已有账号服务。
- 上传解析限制 1 MiB、500 行，Excel 限制解压体积及列数，读第一张工作表，拒绝公式单元格；CSV 支持 UTF-8 BOM 和 GB18030。
- 结果增加可选 display_name；错误使用稳定代码，不回显输入密码。
- 前端使用真实文件按钮、可访问的密码输入、忙碌/禁用/错误/结果状态。输入变化更新幂等键，丢失响应重试保留键。

## 技术决策
复用已安装 openpyxl，无新依赖。沿用 User 的非空唯一邮箱，内部占位邮箱不发送邮件。兼容四列调用，不破坏现有客户端。

## 教师权限收敛
课程名单预检显式接收 allow_account_creation，仅通过管理员门户权限检查后开启；执行时再次检查 context.portal，拦截历史 CREATE 行。异步预检和执行保持原请求 portal。名单详情仅向管理门户的导入创建者提供激活数据，续期服务仅允许管理门户。教师页面删除新建账号统计与激活操作，保留已有账号导入、逐行错误和入班结果。
