# 邮箱验证码注册 Tasks

## 文件清单

| 操作 | 文件 |
| --- | --- |
| 修改 | `backend/apps/accounts/{models,registration,security,serializers,views,urls,errors}.py` |
| 新建 | `backend/apps/accounts/migrations/0005_*email_code*.py`，依赖当前 0004 迁移 |
| 修改 | `backend/education_experiment_platform/settings/base.py`、`.env.example`、`docker-compose.dev.yml` |
| 本地配置 | 根 `.env`，保持 Git 忽略，不输出凭据 |
| 修改 | `frontend/packages/auth-client/src/index.ts` |
| 修改 | 学生和教师 `src/pages/register.tsx`、各自注册测试、学生路由测试 |
| 修改 | `backend/apps/accounts/tests/test_registration.py`、`test_student_number_binding.py`；按需要补充限流测试 |
| 更新生成文件 | `frontend/openapi.json`、`frontend/packages/api-client/src/generated/schema.d.ts` |
| 新建 | 同目录 `deployment.md`，最终测试证据记入 `checklist.md` |

## T1：模型和迁移

依赖：四份文档通过确认。

新增发送时间和失败次数字段，清理旧链接申请。保留已有学号绑定改动。

验证：`manage.py makemigrations --check --dry-run --settings=education_experiment_platform.settings.test`；检查迁移依赖和旧申请失效行为。

## T2：验证码服务

依赖：T1。

生成六位随机码和密钥摘要，实现首次发送、重发冷却、持久化错误次数、过期校验、单次消费及邮件失败回滚。沿用账号创建和教师审核逻辑。

验证：服务测试覆盖前导零、失败次数实际落库、重放、重发失效、邮箱和身份绑定、发送异常。

## T3：接口与限流

依赖：T2。

新增重发序列化器与路由，验证接口采用 email/code；应用 CSRF、门户约束、Redis 额度及错误映射。

验证：API 测试覆盖 202/200、400/403/429/503，包含缺少 CSRF、非法门户和不可用 Redis。

## T4：SMTP 配置

依赖：T3。

新增 SSL 参数、163 占位配置、验证码环境参数与 Compose 透传。仅在本地忽略文件中保存实际发件配置。

验证：检查 SSL/TLS 互斥；只打印非敏感配置状态，检查 `.env` 被 Git 忽略。自动测试使用 locmem 后端。

## T5：前端交互

依赖：T3。

更新共享客户端；两门户增加验证码状态、确认、重发倒计时、错误恢复和邮箱修改；保持现有表单样式。更新旧链接入口和相关测试。

验证：运行两门户注册及学生路由测试；确认六位格式、倒计时、前导零、重发异常与教师审核提示。

## T6：接口文档与回归

依赖：T4、T5。

重新生成 OpenAPI 类型，检查调用点，运行 accounts 相关测试、前端类型检查和两门户构建。

验证：相关后端测试全部通过，前端相关测试、类型检查与构建通过；新失败需定位为本次或既有问题。

## T7：实际发信与部署说明

依赖：T6。

向发件邮箱自身发送一封邮件测试 SMTP，避免向第三方发送；仅记录服务是否接受、时间和异常类别。检查浏览器注册表单布局和行为，写明服务器迁移、配置和邮件复测步骤。

验证：实际 SMTP 发送结果有证据；收件箱实际收到需用户确认，不能以 SMTP 成功代替；checklist 逐项记录实际范围。

执行顺序：T1 → T2 → T3 → T4 → T5 → T6 → T7。
