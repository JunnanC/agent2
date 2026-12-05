# 中文用户名与邮箱找回密码 Tasks

## 文件清单

| 操作 | 文件 | 职责 |
|---|---|---|
| 修改 | `backend/apps/accounts/security.py` | 中文用户名校验 |
| 修改 | `backend/apps/accounts/serializers.py` | 注册及找回字段校验 |
| 新建 | `backend/apps/accounts/password_reset.py` | 找回服务 |
| 修改 | `backend/apps/accounts/models.py`、`migrations/` | 挑战记录 |
| 修改 | `backend/apps/accounts/views.py`、`urls.py` | API |
| 修改 | `frontend/packages/auth-client/src/index.ts` | 客户端方法 |
| 修改 | `frontend/packages/ui/src/login-form.tsx` | 找回入口 |
| 新建/修改 | `frontend/apps/*/src/pages/forgot-password.tsx`、`login.tsx` | 找回界面 |
| 新建 | `backend/apps/accounts/tests/test_password_reset.py` | 后端回归 |
| 修改 | `frontend/apps/*/src/pages/*.test.tsx` | 前端回归 |

## T1：统一用户名规则

**依赖：** 无

**步骤：** 放宽 serializer、服务层和前端输入规则，保留 3–32 字符限制，拒绝空白、控制字符及不允许标点；确认登录标识和唯一性查询使用规范化后的值。

**验证：** 中文注册、中文登录和非法字符测试通过，既有 ASCII 登录测试通过。

## T2：实现密码找回挑战服务

**依赖：** 无

**步骤：** 新增挑战模型及迁移；实现发送、重发、验证码摘要比较、失败次数、TTL、邮件失败回滚和原子密码更新；成功后撤销全部会话。

**验证：** 服务测试覆盖正确码、错误码、过期、重放、重发、限流、未注册邮箱、邮件失败和并发消费。

## T3：接入后端公共 API

**依赖：** T2

**步骤：** 增加 request、resend、confirm 序列化器、视图和路由，接入 CSRF、代理来源和统一错误响应，保持三个门户通用结果。

**验证：** API 测试确认三端点状态码、错误结构和邮箱枚举保护。

## T4：接入共享前端客户端与登录入口

**依赖：** T3

**步骤：** 增加 auth-client 方法；登录表单增加找回链接插槽，学生、教师、平台登录页配置 `/forgot-password`。

**验证：** 三个登录页均可打开找回页面，类型检查通过。

## T5：实现找回页面

**依赖：** T4

**步骤：** 创建各门户页面或共享组件，完成邮箱提交、验证码输入、新密码设置、重发倒计时、错误恢复和成功返回登录。

**验证：** 前端测试覆盖完整成功流程、错误保留输入、重发冷却和窄屏渲染。

## T6：集成验收

**依赖：** T1、T2、T3、T4、T5

**步骤：** 执行迁移、后端 accounts 测试、前端注册/登录/找回测试、类型检查、lint 和构建；更新验收记录。

**验证：** checklist 全部通过，自动测试不连接真实 SMTP。

## 执行顺序

```text
T1 ─────┐
        ├─→ T3 → T4 → T5 ─→ T6
T2 ─────┘
```
