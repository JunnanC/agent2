# 163 邮箱验证码注册：本机与服务器配置

## 已实现的流程

学生、教师填写注册资料后收到六位数字验证码，在页面输入后完成邮箱验证。默认 300 秒有效、60 秒重发冷却、每组最多输错 5 次；每个邮箱每小时最多 3 次发送请求，每个来源地址每小时最多 10 次，首次发送和重发共享额度。冷却中反复请求也会消耗发送请求额度。

学生验证后绑定提交的学号并可以使用邮箱登录。教师验证后仍需管理员审核。冷却结束后，重新提交完整资料可以替换尚未完成的注册申请（包括注册门户），新验证码使旧码失效。仅重发验证码不会更改资料或身份。验证码只保存带密钥的摘要，密码保存哈希。根 `.env` 被 Git 忽略，实际授权码不能填入 `.env.example`。

## 邮件环境配置

```dotenv
EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
EMAIL_HOST=smtp.163.com
EMAIL_PORT=465
EMAIL_HOST_USER=your-address@163.com
EMAIL_HOST_PASSWORD=replace-with-163-smtp-authorization-code
EMAIL_USE_SSL=true
EMAIL_USE_TLS=false
DEFAULT_FROM_EMAIL=your-address@163.com
REGISTRATION_CODE_TTL_SECONDS=300
REGISTRATION_CODE_COOLDOWN_SECONDS=60
REGISTRATION_CODE_MAX_ATTEMPTS=5
```

邮箱账号是发件人；任意正常邮箱都可以作为注册收件地址。授权码来自 163 邮箱开启 SMTP 后的设置，不能使用登录密码。`DEFAULT_FROM_EMAIL` 应与授权邮箱一致。465 使用隐式 TLS，`EMAIL_USE_SSL` 与 `EMAIL_USE_TLS` 不得同时为 true。

后端与 Compose 已透传这些变量。Swarm 支持现有 `EMAIL_HOST_PASSWORD_FILE=/run/secrets/email_host_password`，通过 secret 注入授权码，不在部署文件中写明文。

## GitHub 自动部署密钥

授权码已上传至 GitHub 仓库 `production` 环境的 Actions secret `EMAIL_HOST_PASSWORD`，同一环境配置 `EMAIL_HOST`、`EMAIL_PORT`、`EMAIL_HOST_USER`、`EMAIL_USE_SSL`、`EMAIL_USE_TLS`、`DEFAULT_FROM_EMAIL` 变量。密钥值由 GitHub 加密存储，源码和 PR 只包含引用。

`.github/workflows/cd.yml` 在 production 部署步骤注入这些值。单机 Compose 部署生成仅服务器可读的 `mail.json` 发布覆盖文件；三节点部署将配置注入 API 节点的私有发布清单。只有 Django API 服务接收邮件授权码，数据与运行时服务不接收。未配置该 secret 的部署继续沿用服务器现有 SMTP 配置。

密钥上传不代表已经发布到运行中的服务器。合并代码后，需按现有 CI/CD 流程完成部署，服务器容器才使用此配置；本次没有触发部署或重启线上服务。

更换授权码时，在 GitHub 仓库 Settings → Environments → production → Environment secrets 更新 `EMAIL_HOST_PASSWORD`，之后重新部署。服务器发布配置按原有策略限制访问并包含敏感信息，不得提交回仓库或打印完整配置。

## 本机使用

根 `.env` 已配置本次选定的发件邮箱和 SMTP 参数。Compose 在启动时读取根 `.env`，Django 本机直接运行时需由启动进程加载环境；`settings.local` 在显式设置 `EMAIL_BACKEND` 时使用指定后端，未设置时继续输出邮件到控制台。

本次环境的 Docker 引擎未启动，自动测试和浏览器验收使用隔离数据库，未改动既有业务库。完整本机服务需要 Docker Desktop 运行，且 MySQL、Redis、Celery 与代理正常。

在项目根目录，配置完成并启动 Docker 后按现有部署流程更新：

```powershell
docker compose config --quiet
docker compose build django nginx
docker compose --profile runtime up -d --no-build
docker compose restart kong nginx
```

Compose 的 `migrate` 服务使用专门迁移账号，在应用启动依赖链中执行。更新后检查 `migrate` 成功退出，并确认 `accounts.0005_registration_email_code` 已执行；如果旧的迁移任务容器未重新执行，使用同一新镜像重跑迁移服务。不要使用受限应用账号代替迁移账号。

本机入口为学生 `http://student.localhost:8080/register`、教师 `http://teacher.localhost:8080/register`。Vite 开发端口需以后端和代理配置为准。

## 服务器部署步骤

1. 备份业务数据库，部署本次前后端和迁移文件；此次迁移会清除未完成的旧链接注册申请，正式账号不受影响。旧邮件链接失效，需重新获取验证码。
2. 在服务器注入上述邮件变量或 secret，使用服务器独立的 Django 密钥，并保持多实例密钥一致。密钥轮换会使尚未验证的验证码失效。
3. 执行迁移后启动新应用和前端。服务器按现有[Swarm 部署说明](../Swarm部署.md)使用 `settings.prod`、真实域名、HTTPS、可信来源及可信反向代理设置；开发 Compose 的本地域名与信任配置不能直接作为生产配置。
4. 确保应用容器有出站网络，能够解析 `smtp.163.com` 并连接 TCP 465；安全组、主机防火墙和容器网络均需允许。发送连接超时为 10 秒。
5. 确保 Redis 和 Celery 可用。发送额度保存在 Redis；Redis 不可用时发送请求会返回 503。账号创建的事件转发还依赖现有 Celery/Redis 基础设施。
6. 重建或重新创建应用容器以加载新环境变量；只重启进程不一定更新容器环境。确认发件人、SSL 参数和邮件后端，检查时禁止输出授权码。
7. 使用本人测试邮箱走完学生注册；检查未验证不能登录、验证码正确后可登录、学号绑定正常。教师走完验证后应进入待审核。
8. 在实际 MySQL 和多实例部署下验证并发消费和并发重发，同时检查错误码、邮件投递、限流和事务回滚。SQLite 无法证明数据库行锁在生产中的行为。

## 接口变化

- 首次发送：`POST /api/v2/auth/register`，提交原注册资料，学生必须含 `student_number`。
- 重发：`POST /api/v2/auth/resend-email-code`，提交 `{ "email": "person@example.edu" }`。
- 验证：`POST /api/v2/auth/verify-email`，提交 `{ "email": "person@example.edu", "code": "000007" }`。
- 三个接口均保留 CSRF 与门户约束。旧 `token` 参数不再用于邮箱注册验证；其他学生激活流程不变。
- 429 响应的 `error.detail.retry_after` 表示等待秒数。验证码无效返回 `INVALID_VERIFICATION_CODE`；错误次数耗尽返回 `VERIFICATION_ATTEMPTS_EXCEEDED`；邮件发送失败返回 `EMAIL_SERVICE_UNAVAILABLE`。

已注册邮箱、不存在的待验证申请、跨门户的重发请求保持通用发送响应，不保证每个 202 都产生一封新邮件。

## 验证证据

详见 [checklist.md](checklist.md)。真实 SMTP 接受发送仅证明服务端提交成功，实际收到仍需查看收件箱和垃圾邮件箱；个人邮箱投递额度和风控由邮件服务商决定。
