# 最新报告修复验收（2026-12-07）

## 已完成

- [x] 独立工作树：`C:\Users\GAN45\.codex\worktrees\report-followup-20261207\agent2`，分支 `codex/report-followup-20261207`，基线 `eb07dfd`。
- [x] 联网搜索增加备用源；区分真实空结果、HTTP 失败、超时、无效响应、HTTP 200 验证页、供应商错误和正文读取失败。
- [x] 搜索空列表仍保留真实渠道；日志和检索记录保留安全错误码；学生看到真实的查询失败状态。
- [x] 教师课程直接入口和“教学班管理”均可打开“延期申请”，列表与入班申请独立。
- [x] 查看学生、实验、原期限、申请期限、理由和申请时间；批准、拒绝携带版本，刷新状态；冲突后阻止重复审批。
- [x] 接口回归确认拒绝不修改截止时间，批准后更新截止时间，已有作答重新开放和重复决定保护通过。
- [x] 草稿旧版本请求被拒绝且不覆盖新内容；本次仅补验，不作为已发现并发缺陷。
- [x] Docker 按用户分工仅交接；报告追加“Docker 回收问题交接”，本分支未修改 Docker/运行时文件。
- [x] 原目录 21 个关联文件的哈希与复制前一致，未搬走或覆盖原有代码；原报告仅追加用户要求的 Docker 交接。
- [x] 排除另行处理的 AI 多选题文件与测试，本次无需等待其修改。

## 本轮验证证据

- 后端：`pytest apps/agents/tests/test_web_search.py apps/experiments/tests/test_report_followup.py apps/experiments/tests/test_direct_experiment.py apps/experiments/tests/test_services.py apps/experiments/tests/test_overall_submission.py -q`，65 项通过。
- 前端：三个测试文件 `student-api-ui.test.tsx`、`extension-requests.test.tsx`、`enrollments.test.tsx`，33 项通过。
- 共享包、教师端、学生端 TypeScript 检查通过；修改文件 Ruff、ESLint 和 diff 空白检查通过。
- `npm run build:teacher` 与 `npm run build:student` 均通过，保留已有大体积代码编辑器包提示。
- 本机真实网络：百度请求不可用后切换 Bing，返回真实链接；正文读取成功，检索状态 FOUND，来源为 `Welcome to Python.org`，URL 为 `https://www.python.org/`，引用编号 1。证据保存在本工作树 `outputs/search-network-check.json`。该验证证明开发机搜索及引用链路可用，不认定为测试服务器根因或具体学科问题的引用质量验收。
- 原目录上一轮界面截图已完成桌面、平板和手机检查；本轮新增的教学班管理入口由组件集成回归覆盖。

## 后续分工

- [ ] 部署前提供本分支提交版本，部署后由测试对话复测搜索真实网络和指定官方问题的引用，以及延期批准/拒绝与学生截止时间同步。
- [ ] Docker 由用户指定的对应负责人获取测试服务器容器、进程、卷及执行预留额度的回收证据，不在本次代码修复范围。

本轮没有部署、重启、批准测试服务器现有申请或清理任何服务器容器；没有创建/合并 PR 或推送主分支。报告随同本次代码交付保留，待后续上传。
