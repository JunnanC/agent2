# 弹窗复制修复 Checklist

- [x] 重现 HTTP 原生弹窗复制问题（真实浏览器与系统剪贴板）。
- [x] 现代 API、无 API、拒绝、原生弹窗、ARIA 弹窗、焦点及选区恢复通过（工具测试）。
- [x] 管理员激活码完整复制及成功/失败反馈通过（组件测试）。
- [x] 教师邀请码复制通过，教师不恢复激活码操作（组件回归）。
- [x] 教师/管理端类型检查、构建、定向 ESLint 通过。
- [x] HTTP 浏览器点击后系统剪贴板精确匹配邀请码和激活码，手机布局无新增溢出（浏览器）。

## 2026-12-05 实际证据

根因：局域网 HTTP 中 `isSecureContext=false`、`navigator.clipboard` 不存在。旧回退把 textarea 挂到 body，但原生 showModal 弹窗使弹窗外元素 inert，无法取得有效选区。旧生产构建点击提示“邀请码已复制”，系统剪贴板与课程码对比为 False；修复后同一环境对比为 True，并确认焦点恢复及临时节点已清除。

管理员完整激活码（含冒号、短横线、下划线的长字符串）复制后系统剪贴板精确对比为 True。复制只改变本地剪贴板，不调用业务写接口；测试使用隔离模拟 API 和虚构代码，无真实账号或业务数据改动。

- Vitest：共享工具、教师兼容工具、教师名单/邀请码、管理员课程导入共 23 项通过。
- 类型检查：UI 包、教师端 tsc 通过，管理端构建包含 tsc；改动 TS/TSX ESLint 通过。
- 教师和管理端生产构建均通过，保留已有编辑器大分包提示。
- 桌面/平板/手机截图已人工复核，手机复制按钮高 44px，长码换行，页面无横向溢出。沿用原站设计，只把手机端复制按钮从码旁移到下方，避免被挤成竖排。
- 组件 lint：0 FAIL、0 WARN；最终页面 inspect：0 FAIL、2 WARN（既有米色配色与空学生列表留白）。
- 截图：`outputs/clipboard-course-http-fixed.png`、`outputs/clipboard-activation-final-{desktop,tablet,mobile}.png`；自动检查 `outputs/clipboard-inspect/report.json`。

修复已完成，尚未部署实际服务器。
