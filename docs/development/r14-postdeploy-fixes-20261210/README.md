# R14 部署后修复 PR 交接

本 PR 基于 `4e76ec169cc7e1a538f203edab80b71b4ded1851`（当前 origin/main），分支 `codex/r14-postdeploy-fixes-20261210`。只提交本次相关代码、受控测试及脱敏交接文档；原工作区和未提交成果完整保留，原始私有响应/教师解析/隐藏用例/凭据不随 PR 上传。

未达到公开条件时，页面、API 和 AI 解析均不暴露教师答案；已发布后保留合法学习功能。生成请求形成统一的更新/覆盖/追加契约，明确数量优先于字段默认值，逐题验证完整答案和语义。研究支持正常编号/来源列表，优先沿实际链接发现目标正文。准备消息和运行回调按代次隔离，继续要求真实 RUNNING 才能运行。

教师表单保留 main 已有的请求快照和编辑保护；覆盖时同步更新指导，50题上限不阻止局部更新或完整覆盖。没有将旧工作区的另一套表单实现或无关测试一起提交。

## PR 分支实测（2026-12-10）

| 检查 | 实际结果 |
|---|---|
| 后端 experiments / agents / workspaces / reports / labtemplates | 466 passed, 3 skipped（MySQL 行锁前置） |
| 前端全套 | 70文件，361 passed |
| 6条历史原请求受控重放（原请求留本地 private） | 1个逐条测试通过，全部本地HTTP200；非真实AI |
| 后端全仓ruff | 通过 |
| 14个相关后端实现和新测试文件mypy | 通过 |
| 三端TypeScript类型检查、三端生产构建 | 通过 |
| 改动文件ESLint、Django check、迁移漂移dry-run、diff检查 | 通过 |
| 前端全仓ESLint | 未通过：既有lab-environments.tsx的Fast Refresh导出规则1项，与本PR无改动 |
| 后端全仓mypy | 原修复阶段未通过；本PR只重跑相关14文件，不宣称全仓通过 |

原工作区修复报告记录468个后端和358个前端通过；该数字属于原工作区。隔离到main后排除原有未提交测试，并保留/增加主线前端测试，以上表格才是本PR验证结果。

## 剩余前置与风险

没有部署、迁移、改共享配置或合并。真实AI、真实搜索/浏览器E2E、MySQL锁和真实Docker RUNNING均未在本PR准备阶段重验。历史线上workspace准备失败的底层原因仍需按trace取得worker异常链及Engine响应；新增安全阶段码便于定位，不能据此认定运行能力恢复。课程KB为空及ACTIVE profile未绑定的混合引用继续标记前置阻塞。

- [修复阶段原报告](fix-report.md)（存档，不能把其中旧工作区数值当作PR数值）
- [103项历史与累计清单](cumulative-acceptance-checklist.md)
- [完整部署后复验清单](postdeploy-verification-checklist.md)
- [PR分支实际验证命令](verification-commands.md)

私有完整证据仍位于原项目的 `outputs/r14-postdeploy-fixes-20261210/private/`，不在仓库中。
