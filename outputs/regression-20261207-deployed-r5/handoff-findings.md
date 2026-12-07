# 第五轮浏览器实测缺陷转交（2026-12-07）

详细复现和全部通过项已追加到项目根目录 `functional-test-report-2026-12-07.md`，以顶部最新总结和文末第五轮为准。本轮没有修改业务代码。

实测后端自报 `0.15.0-p15 / 54ef0ef0b41005c05c299ed41a6389e7d4e91e93`；教师前端资源 `index-BLTwk7pt.js`，前端独立提交号未核实。不推断这些修复是否已经部署。

## 前后端需要处理

| 缺陷 | 最短复现与实际结果 | 证据 |
|---|---|---|
| **BUG-R5-01 / P1：AI 多选退化为单选并错判** | 教师新建实验，明确要求 3 道 MULTIPLE_CHOICE、各有多个正确项。生成响应仍全为 SINGLE_CHOICE、答案仅 `["0"]`，解析却为 AB / ABD / ABC。保存重开、发布后学生控件均为 radio。第一题选 B 判 0；第二、三题只选 A 却判正确。手工多选的四种判分同期通过。 | `ai-generated-draft.png`、`ai-generated-draft-network.json`、`draft-reopen-a.png`、`teacher-choice-grading.txt/.png`、`student-published-choice-grading.txt/.png` |
| **BUG-R5-02 / P1：教师无延期审批入口** | 课程 `01M975BGWP2E48R0HR7B0VQ4DV` 的功能和教学班管理弹窗都无延期审批。只读接口有 PENDING 请求 `01M97SWKJCCP122NA8GPSYVXZX`、版本 1、decisions=[]，拟延至 12 月 15 日 23:59。没有通过接口代为审批。 | `teacher-management-entry.txt/.png`、`extension-pending-api.json` |
| **BUG-R5-03 / P2：学生看不到已有待审延期状态** | 任务 `01M97QJJNDPMRHAYVBGKQFB9ZW` 详情仅显示原截止 12 月 14 日 23:59，申请延期仍打开空表单；无已有 PENDING、原因、拟延至时间。后端记录真实存在。未再次提交申请。 | `extension-student-still-pending.txt/.png`、`extension-pending-status-not-shown.txt/.png`、上述只读响应 |

AI 复现数据：发布/设计 `01M981B6KC4S7DXGVDCXPE77FT`，学生任务 `01M981JZCYB1SDD0FWND9P2CFQ`，名称“回归R5-AI多选与并发-20261207”，已交卷并发布测试成绩 30/100。请保留此证据数据，修复后另建回归实验验证生成到判分的完整链路。

## 转运行时 / 部署 / 网络负责人定位

- **BUG-R5-04：搜索无可引用结果，错误类别未核实。** 实际问 Python 官方 sorted() 稳定性，要求联网、读取正文、返回标题/URL/引用；返回 BAIDU/NO_RESULTS，来源和引用为空，tool_calls 为空。模型声称不是认证/超时/解析/正文失败，实际响应不足以证明该排除。trace `e04d5b68862ad0d3ff48988e7634abb3`，助手消息 `01M981A2GQDWAXX00W7VSXG2S0`。见 `assistant-search-result.txt/.png` 及网络。需要真实搜索和正文读取结果、可排查错误分类；当前不定根因或责任层。
- **新增环境失败观察。** 新任务 `01M981JZCYB1SDD0FWND9P2CFQ` 提示环境准备失败，workspace 业务状态 FAILED，代码可保存、运行按钮禁用；原任务同期可以运行。trace `45e0329db07ab8da2174ea6f61375dc0`，见 `new-experiment-environment-failed.txt/.png` 及网络。未观测重试成功与否，未定位为配额、镜像或 Docker 故障。
- **容器回收待负责人观测，无泄漏结论。** 原任务 `01M97QJJNDPMRHAYVBGKQFB9ZW`，题目 `01M97QJJJWJCW1Y5WH2N1GPY9Z`；自测执行 42、43 分别 TIMEOUT/9197ms、TIMEOUT/8770ms，执行 44 正常 PASSED/4142ms、stdout=3。见 `evidence-summary.json` 和 `timeout-*.txt/.png/*-network.json`。这些编号来自实际浏览器请求；没有对应容器 ID、进程、临时卷或额度释放证据。不要把长期 workspace RUNNING 或配额非零当作泄漏。

## 已通过，避免重复报错

- 草稿完整前置条件和保存成功后，两个页面同版本，旧页保存返回 412 ROW_VERSION_CONFLICT，显示冲突文案、保留输入、最终数据仍为先保存的 A。
- 手工多选 AB 正确、A 漏选、ABC 多选、空白未答，师生判分一致；刷新保留答案。
- 新生成的隐藏用例未出现在学生页面或已捕获学生响应；已发布旧报告不再显示“AI 建议待确认”。
- 管理员混合导入成功 1、失败 4，既有账号姓名不被覆盖；真实下载仅包含成功行的激活码，错误码拦截、正确激活、学号密码登录均通过。
- 环境名称前端限制 120 字。同名环境实际允许创建且未覆盖原项；若产品要求禁止同名，需先明确唯一性规则，目前仅记录实际行为。

仅转发本文件、报告和必要的脱敏截图/响应。`private-*`、`private-raw/` 包含测试密码、激活码原件或原始含码响应，请保留本地。
