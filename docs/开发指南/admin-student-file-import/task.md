# 学生文件建号 Tasks

1. 修改 accounts/student_imports.py 和 student_import_views.py：新增文件规范化、双列导入及统一密码；添加 backend/apps/accounts/tests/test_student_imports.py 场景。验证：定向 pytest 及 ruff。
2. 修改 frontend/packages/api-client/src/index.ts、StudentImport.tsx、Console.tsx、console.css：上传、下载模板、密码、结果、刷新及页面接入。验证：组件/Console/API 契约测试。
3. 完善输入切换、大小/格式错误与重试验证，运行管理端生产构建和定向 lint。验证：命令通过。
4. 本地预览生产构建，浏览器核查桌面与手机导入入口、模板和结果布局。记录实际证据并完成 checklist。

顺序：1 → 2 → 3 → 4。
