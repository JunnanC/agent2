# 验收

- [x] 教师列表明确区分账号状态和资格状态，待审核可筛选。
- [x] 通过提交正确用户版本、原因、幂等键；拒绝提交正确资格版本和原因。
- [x] 成功刷新，版本冲突保留原因且不假改状态；沿用原有近期认证重试处理。
- [x] 注册教师审核前不能登录，通过后登录成功，拒绝后不能登录。
- [x] 相关测试、类型检查、lint、构建及页面检查通过。

2026-12-05 验证：管理端测试 18 项通过；注册与账号 API 测试 25 项通过；全前端类型检查、所改文件 ESLint、后端 Ruff 和管理端构建通过。浏览器使用隔离模拟 API 验证通过和拒绝后刷新状态与待审核数；1440、768、390px 检查，修复手机操作栏横向溢出，390px 表格无横向溢出。截图位于 outputs/teacher-review-*.png。未修改或批准真实教师账号，未部署服务器。

## 局域网 HTTP 点击无反应修复

此前 localhost 验证不能覆盖局域网 HTTP 的浏览器能力差异：审核按钮在打开弹窗前直接调用仅安全上下文提供的 crypto.randomUUID，普通 HTTP IP 下抛错。改为复用 auth-client 的 newIdempotencyKey，并将管理端其他直接调用一并替换。共享方法通过函数类型检查选择原生实现或兼容路径。

- [x] 回归用例先复现 TypeError，再验证缺少 randomUUID 时通过和拒绝均可弹窗并提交。
- [x] 管理端与请求客户端共 30 项测试通过，类型检查、所改文件 ESLint、管理端生产构建通过。
- [x] 使用生产构建在本机局域网 HTTP 地址验证，isSecureContext=false、crypto.randomUUID 为 undefined，两种操作均成功。
- [x] 本地隔离 API 收到真实 POST 和 PATCH，审核原因、版本头、通过操作幂等键均正确，列表状态更新。

证据：outputs/teacher-review-http-fixed.png、outputs/teacher-http-writes.jsonl。未修改实际服务器账号或部署服务器。
