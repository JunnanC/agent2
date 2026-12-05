# 学生文件建号 Tasks

1. 修改 accounts/student_imports.py 和 student_import_views.py：新增文件规范化、双列导入及统一密码；添加 backend/apps/accounts/tests/test_student_imports.py 场景。验证：定向 pytest 及 ruff。
2. 修改 frontend/packages/api-client/src/index.ts、StudentImport.tsx、Console.tsx、console.css：上传、下载模板、密码、结果、刷新及页面接入。验证：组件/Console/API 契约测试。
3. 完善输入切换、大小/格式错误与重试验证，运行管理端生产构建和定向 lint。验证：命令通过。
4. 本地预览生产构建，浏览器核查桌面与手机导入入口、模板和结果布局。记录实际证据并完成 checklist。

顺序：1 → 2 → 3 → 4。

5. 收敛教师建号权限：修改课程导入预检和执行、详情及续期服务；将现有激活测试转为管理员场景，并补充教师未知学号、历史 CREATE 重试及异步入口回归。验证：相关后端测试。
6. 删除教师页面建号/激活操作，更新不存在账号的提示。验证：教师名单与管理员导入前端回归、教师生产构建、定向 lint、浏览器页面检查。
