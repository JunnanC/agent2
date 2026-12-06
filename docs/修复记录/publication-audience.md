# 发布实验时选择学生

验证日期：2026-12-06。

## 流程及本次补齐

当前源码的课程实验列表、实验发布列表（包括教学班管理中的发布列表）、模板编辑发布入口均使用 `PublicationAudienceDialog`。弹窗确认后才调用实际发布接口，传入选课记录 ID；后端按冻结名单创建实验任务。

本次补齐搜索/全选的范围和发布中的状态约束，并加入此前缺失的独立组件、入口及真实分配回归：

- 搜索姓名、学号（包括前导零），切换搜索保留已勾选学生。
- “一键全选”覆盖完整在读名单（自动读取所有分页）；表头勾选仅选择当前搜索结果，并显示说明文字，避免搜索后意外选择隐藏学生。
- 单选、多选和取消全选均可用；确认按钮显示实际发布人数，未选择时禁用。
- 只接受当前名单中的在读学生；名单加载、刷新或失败时禁止发布，发布中锁定搜索、勾选和关闭操作。
- 关闭再打开会清空名单选择和搜索。取消不发送发布命令。

## 自动化验证

- 前端 16 项通过：学生弹窗 6 项、课程主要发布入口 2 项、实验发布列表 5 项、模板编辑发布 3 项。
- 后端实验 API 18 项通过（隔离 SQLite，`--nomigrations`）。新增用真实 Cookie、CSRF、幂等中间件发送选择名单的回归：3 人选 2 人，只有 2 人获得任务，未选学生任务列表为空；重复命令不会重复创建任务。
- 教师端生产构建、TypeScript、变更前端 ESLint 和后端 Ruff 通过。

```powershell
# frontend/
npm test -- --run apps/teacher-web/src/components/publication-audience-dialog.test.tsx apps/teacher-web/src/app/course-publication.test.tsx apps/teacher-web/src/pages/template-editor.test.tsx apps/teacher-web/src/pages/publishing.test.tsx
npm run build:teacher
npx tsc -p apps/teacher-web --noEmit

# backend/
../.venv/Scripts/python.exe -m pytest -q --nomigrations apps/experiments/tests/test_api.py
../.venv/Scripts/python.exe -m ruff check apps/experiments/tests/test_api.py
```

## 实际浏览器及数据库验收

使用构建后的教师端连接完整 Django WSGI 请求链路、已迁移的独立 SQLite 数据库。替换 Redis 登录限流和异步 outbox 投递，发布接口、选课校验、受众冻结及任务创建均使用真实实现，没有模拟发布响应。

测试班包含张三、李四、王五 3 名在读学生及 1 名待审核学生。

| 操作 | 数据库实际结果 |
| --- | --- |
| 课程实验列表点发布，按学号搜索张三、按姓名搜索李四并勾选 | SELECTED，恰好创建张三、李四的 2 个任务；王五没有收到 |
| 实验发布列表点发布，一键全选后确认 | SELECTED，恰好为 3 名在读学生创建 3 个任务 |
| 勾选后取消，再次打开 | 仍为 DRAFT，无任务，选择已清空 |
| 教学班管理 → 实验发布 → 发布 | 内层选择弹窗可输入和勾选，取消只关闭选择弹窗，外层管理弹窗保留 |

390 像素手机视口也已实际完成全选发布，界面无水平溢出。待审核学生未出现在待选名单中。截图、操作脚本和最终数据库核对 JSON 存在本机 `.tmp/publication-audience-20261206/`。

## 发布要求

本次未修改远端服务器或生产数据。部署必须包含新的 `publication-audience-dialog.tsx` 文件及已有的三个发布入口、API 客户端 `selected_enrollment_ids` 和后端 SELECTED 受众支持；仅重启旧镜像不会载入它们。

同步这些源码后沿用项目的部署配置重建前后端镜像：

```powershell
docker compose build django nginx
docker compose --profile runtime up -d --no-build
docker compose restart kong nginx
```
