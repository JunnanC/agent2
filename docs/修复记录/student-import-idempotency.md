# 学生批量导入预览被幂等中间件拦截

验证日期：2026-12-06。

## 原因和修复

选择文件后，管理端向 `/api/v2/platform/student-imports/preview` 发出 multipart POST，未携带 `Idempotency-Key`。全局 `IdempotencyKeyMiddleware` 默认拦截缺少该请求头的 POST，返回 428；视图尚未执行，页面因此没有字段映射并禁用创建按钮。

之前的组件测试模拟 API，后端测试和浏览器预览夹具直接执行视图，绕过全局中间件，所以无法发现部署后的故障。

- API 客户端为每次预览生成并传递幂等键，兼容尚未更新的后端。
- 后端为这个只读取文件、没有账号写入的具体预览路径豁免幂等键，兼容仍缓存旧客户端的页面；登录、门户权限和 CSRF 校验仍执行。
- 创建账号路径仍强制要求幂等键，同一命令重试返回相同激活码，避免重复创建。
- 新增 `test_student_import_http.py`，从真实管理员登录、Cookie、CSRF 进入完整 Django Client 请求链路，覆盖 Excel/CSV 预览、重读、文件错误、创建、导出和命令重放。

## 已执行的验证

| 验证 | 实际结果 |
| --- | --- |
| 修改前新增前端请求头断言 | 失败：预览请求 `Idempotency-Key` 为 null，复现缺陷 |
| 前端 API、导入组件、认证请求层回归 | 28 项通过 |
| 新 HTTP 测试，实际执行数据库全部迁移 | 5 项通过 |
| 学生导入、HTTP、账号 API、健康/中间件回归 | 43 项通过，1 项跳过（可选外部名单文件未指定） |
| 管理端生产构建及 TypeScript 编译 | 通过；Vite 提示现有大包体积警告 |
| 共享包 TypeScript 和变更前端 ESLint | 通过 |
| 变更后端 Ruff | 通过 |

复现/回归命令（分别在 `frontend/`、`backend/` 运行）：

```powershell
npm test -- --run packages/api-client/src/student-contract.test.ts apps/admin-web/src/console/StudentImport.test.tsx packages/auth-client/src
npm run build:admin
npm run typecheck:packages
npx eslint packages/api-client/src/index.ts packages/api-client/src/student-contract.test.ts

../.venv/Scripts/python.exe -m pytest -q apps/accounts/tests/test_student_import_http.py
../.venv/Scripts/python.exe -m pytest -q --nomigrations apps/accounts/tests/test_student_imports.py apps/accounts/tests/test_student_import_http.py apps/accounts/tests/test_api.py education_experiment_platform/tests/test_health.py
../.venv/Scripts/python.exe -m ruff check apps/accounts/tests/test_student_import_http.py education_experiment_platform/middleware.py
```

## 浏览器验收

使用 ego-browser 操作管理端生产构建，连接完整 Django WSGI 应用及独立、已迁移的 SQLite 数据库。仅替换外部 Redis 登录限流和异步 outbox 投递；导入请求经过真实门户、认证、CSRF、幂等中间件、路由和数据库。

- 管理员实际登录成功。
- Excel 标题/空行自动识别，表头第 3 行；两条学生记录保留学号前导零。
- 空工作表显示无数据；切回名单和修改表头均成功预览。
- 姓名和学号映射到同一列时禁用提交；恢复映射后可创建。
- 创建 2 个 Excel 测试账号并实际下载激活码工作簿；重新下载字节一致。
- CSV 创建 1 个测试账号，实际下载对应激活码工作簿。
- 再次导入相同 Excel，两行均提示学号已存在；数据库仍只有 3 个测试账号及 3 条激活记录。
- 在已登录浏览器中模拟旧客户端省略幂等键，预览返回 200，未增加账号或激活记录。
- 用 openpyxl 打开实际下载文件，核对导出学号和行数正确。
- 原始请求记录、下载文件及独立浏览器脚本保存在本机 `.tmp/student-import-http-20261206/`，不加入版本库。

SQLite 测试不证明生产 MySQL 的并发锁语义。本次没有修改事务或锁行为。本机 Docker 引擎未运行，未执行 Docker 镜像构建或更改远端 `192.168.100.3:1027` 部署。

## 部署要求

将本次源码同步到部署主机后，在项目目录重建前后端镜像。仅重启旧容器不会载入新代码。沿用项目现有 Compose 文件选择与环境配置：

```powershell
docker compose build django nginx
docker compose --profile runtime up -d --no-build
docker compose restart kong nginx
```

如果此前的学生激活账号改动尚未部署，还需包含已有 `accounts/0007_studentaccountactivation.py` 迁移，并确认项目 `migrate` 初始化服务完成；本次幂等修复自身没有新增迁移。

部署后，用测试名单检查预览请求返回 200、出现字段映射、创建结果和激活码实际下载。前后端应一起发布；前端请求头和后端兼容处理分别覆盖发布先后顺序的过渡期。
