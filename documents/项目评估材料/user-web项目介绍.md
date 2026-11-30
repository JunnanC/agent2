# 教学云实验平台 v2（学生用户端）面试介绍

## 1. 项目概况

我参与的是教学云实验平台 v2 的学生用户端 `user-web`。项目面向课程实验教学，由管理员端、教师端和学生端组成，后端统一使用 Django，数据和基础设施包括 MySQL、Redis/Celery、MinIO 以及实验运行时。

学生端主要服务学生完成一条完整的实验流程：登录后浏览课程、选课，查看个人实验任务，启动实验环境，在 WebIDE、Notebook 或 Terminal 中完成实验，保存工作区并运行测试，编写和提交实验报告，查看教师审核结果，最后下载归档成果。

## 2. 我的工作

我的职责是辅助 `user-web` 的页面和交互开发，主要工作包括：

- 使用 React、TypeScript 和 TanStack React Query，基于后端 `/api/v2` 接口完成课程、任务、工作区、报告、审核和归档页面；
- 使用 React Query 管理服务端数据、缓存、轮询和请求刷新；
- 参与工作区 Session、模板展示、快照保存、测试、检查点和提交流程；
- 处理登录保护、SSE 实时事件、加载中、空数据、权限错误、版本冲突和网络异常；
- 配合后端联调 ETag、幂等键、Trace ID、workspace token 等接口约定，并补充组件测试和 E2E 场景。

## 3. 技术栈

前端使用 React、TypeScript、Vite、React Router 和 TanStack React Query，测试使用 Vitest、Testing Library 和 Playwright。项目还封装了几个共享包：`api-client` 负责接口类型、统一请求、ETag 和幂等请求；`auth-client` 负责 CSRF、登录和 Session；`event-client` 负责 SSE、断线重连和轮询降级；`query-keys` 统一缓存键；`ui` 提供门户布局、状态和表单组件。

后端及部署环境使用 Django REST Framework、MySQL、Redis/Celery、MinIO、Nginx 和 Docker。前端构建后由 Nginx 托管，浏览器通过 Nginx 和 Kong 访问 API，工作区请求再转到 workspace-gateway。开发时使用 Docker Compose，候选生产环境使用 Docker Swarm。

## 4. 我重点参与的三个难点

### （1）实验工作区生命周期

工作区不能在点击“开始”后直接认为可用。页面先读取任务状态，任务满足条件后再调用进入工作区接口，取得短期 workspace token、过期时间和能力列表。前端根据后端返回的能力显示 WebIDE、Notebook、Terminal 或 Preview，不自己拼接运行时地址。

工作区状态通过 SSE 实时更新，断线后降级为轮询；Session 临近过期时自动续签，失效或撤销后清理内存中的 token。这样可以让页面状态和后端实际状态保持一致，也避免把敏感的运行时地址和长期凭证暴露给浏览器。

### （2）工作区保存和并发冲突

保存请求会携带客户端序号、基础版本和当前快照。成功后更新服务端版本和 ETag；如果返回 `412`，说明其他页面已经修改过，页面会提示版本冲突，让学生重新选择保留服务端内容还是本地内容。

在旧版草稿模式下，网络断开时先把草稿放入按任务隔离的 IndexedDB 队列，恢复网络后按顺序同步。页面因此能够区分“正在编辑、保存中、已同步、保存失败和版本冲突”，降低网络波动造成的数据丢失风险。

### （3）实验提交和重复点击

提交前页面会检查任务状态、有效快照、报告保存状态、附件扫描结果和测试结果；最终校验仍由后端完成。为防止重复提交，按钮 loading 状态会立即禁用操作，请求中的 ref 防止同页并发，`RequestIntent` 生成稳定的 `Idempotency-Key`。即使用户重复点击或请求重试，后端也只创建一次报告、只推进一次任务状态。

## 5. 一段可以直接口述的介绍

“我参与的是教学云实验平台 v2 的学生用户端开发。这个端不是简单的课程列表，而是把学生从选课、启动实验、进入 WebIDE、保存代码、运行测试，到提交报告、查看审核和下载归档成果串成完整流程。我主要负责页面接入和交互状态，使用 React、TypeScript、React Query，并配合共享的 API、认证和 SSE 客户端。项目中比较有挑战的是工作区生命周期、快照保存的版本冲突，以及提交时的幂等控制。我的处理思路是让前端以服务端状态为准，用 SSE 和轮询保持同步，用 ETag 处理并发修改，再通过 loading、请求锁和幂等键避免重复操作。”

## 6. 部署和验证

本地执行 `npm run dev:user` 启动用户端，Vite 将 `/api`、`/workspace` 和 `/files` 代理到后端。构建时用 Docker 多阶段构建生成 `dist/user-web`，由 Nginx 提供静态文件，并把 API、SSE、工作区和文件下载分别反向代理到对应服务。常用验证包括 TypeScript 类型检查、`npm run build:user`、组件测试和用户端 Playwright E2E 测试。
