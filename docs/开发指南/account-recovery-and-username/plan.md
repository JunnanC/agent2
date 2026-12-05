# 中文用户名与邮箱找回密码 Plan

## 架构概览

后端在 accounts 模块中扩展用户名验证规则，并新增独立的密码找回挑战记录。找回挑战保存规范化邮箱、验证码摘要、过期时间、发送冷却和失败次数，不保存新密码；验证成功后在事务内更新密码哈希并撤销该用户所有会话。

前端共享 auth-client 增加请求方法；学生、教师和管理端登录页增加找回入口，并各自提供找回页面。找回页面分为提交邮箱、输入验证码和设置新密码三个状态，沿用注册页的邮件验证码交互和门户样式。

## 核心数据结构

### PasswordResetChallenge

- `email`：规范化邮箱，唯一未完成挑战。
- `token_hash`：服务端密钥摘要后的六位验证码。
- `expires_at`：验证码过期时间。
- `last_sent_at`：最近发送时间，用于 60 秒冷却。
- `failed_attempts`：错误次数，达到 5 次后失效。
- `created_at`：创建时间。

### API 请求

- `POST /api/v2/auth/password-reset/request`：`{email}`，返回统一 202 状态。
- `POST /api/v2/auth/password-reset/confirm`：`{email, code, new_password}`，成功返回 200。
- `POST /api/v2/auth/password-reset/resend`：`{email}`，返回统一 202 状态。

## 模块设计

### accounts.security / serializers

职责：放宽用户名字符集至中文、字母、数字、点、下划线和短横线；拒绝空白、控制字符和其他标点。注册、管理端创建和资料修改使用一致规则。密码找回请求校验邮箱、验证码和新密码格式。

### accounts.password_reset

职责：生成六位验证码、摘要、发送邮件、重发、验证失败计数、原子更新密码和撤销会话。已注册邮箱之外的请求返回同样的通用结果；邮件发送失败回滚挑战写入或更新。

### accounts.views / urls

职责：提供三个公共认证端点，强制 CSRF、门户约束、来源限流及统一响应。确认接口锁定挑战和目标用户，在同一事务中验证挑战、更新密码、删除挑战并撤销会话。

### auth-client

职责：封装三个密码找回请求，保持 ApiError 结构和 CSRF 自动处理。

### portal 前端

职责：登录页显示“找回密码”链接；找回页显示邮箱输入、验证码输入、新密码输入、重发倒计时和错误提示。成功后返回登录页并提示新密码可用。

## 模块交互

1. 用户从任一门户登录页进入 `/forgot-password`。
2. 页面调用 request 端点；服务端规范化邮箱，检查账号存在性，必要时创建或更新挑战并发送验证码。
3. 用户输入验证码和新密码，页面调用 confirm 端点。
4. 服务端锁定挑战，比较摘要并累计失败次数；成功时锁定用户、写入新密码哈希、撤销全部会话、删除挑战并提交事务。
5. 页面清除敏感状态，提示用户使用新密码重新登录。

## 文件组织

```text
backend/apps/accounts/
├── models.py                 — PasswordResetChallenge
├── password_reset.py         — 找回密码服务
├── serializers.py            — 用户名及找回请求校验
├── views.py                  — 找回密码 API
├── urls.py                   — 公共路由
├── migrations/               — 新表迁移
└── tests/                    — 用户名和找回流程测试
frontend/packages/auth-client/src/index.ts — 找回 API 客户端
frontend/packages/ui/src/login-form.tsx    — 登录页找回入口插槽
frontend/apps/*/src/pages/forgot-password.tsx — 各门户找回页
frontend/apps/*/src/pages/login.tsx           — 找回链接
```

## 技术决策

| 决策点 | 选择 | 理由 |
|---|---|---|
| 用户名字符集 | Unicode 中文汉字 + ASCII 标识字符，拒绝空白和控制字符 | 满足中文用户名，同时保持登录和唯一性稳定 |
| 找回验证码 | 复用注册验证码的摘要、TTL、冷却和失败计数模型 | 减少安全逻辑分叉，保持用户体验一致 |
| 未注册邮箱响应 | 始终返回 202 通用状态 | 防止邮箱枚举 |
| 密码更新 | 挑战锁、用户锁和事务内哈希更新 | 防止并发重复消费及部分更新 |
| 会话处理 | 成功找回后撤销该用户全部会话 | 避免旧会话继续使用旧凭据 |
