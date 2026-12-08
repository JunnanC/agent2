# 第七轮修复交接（2026-12-08）

项目：教学实验平台
工作树：`C:\Users\GAN45\.codex\worktrees\r7-search-guidance\agent2`
分支：`codex/r7-search-guidance`

## 证据支持的原因

第七轮失败场景的代码链路确认了两个原因：

1. 搜索适配器能返回 HTTP 200 的搜索页，但 `CourseResearch` 将任意非空结果视为可用结果，没有判断结果是否与问题相关，也没有在无关结果后改写查询。因此 Bing 返回 Python 首页/下载页时，流程仍把状态记为 `FOUND`，模型无法发现 `Sorting Techniques`。
2. 网页读取后只把截断正文作为 `snippet` 保存，回答层没有被强制绑定到可核验正文句子；搜索成功、结果相关、正文读取成功、引用有正文支持没有分开表达。
3. 生成边界已有保存/发布校验。本次保留教师答案和解析字段，并增加多次已知泄露样本回归，避免通过删除普通 `A/B` 教学文本来“修复”。

## 实施内容

- `backend/apps/agents/course_research.py`
  - 对搜索结果做词项相关性筛选；Python 排序问题在结果不相关时进行有限查询改写。
  - 结构化记录每次查询、提供方、结果 URL、搜索状态、相关性状态、正文读取状态、错误码和 evidence。
  - `summary()` 分开返回 `search_status`、`relevance_status`、`read_status`、`citation_status`；不把 `FOUND` 当作完整成功。
  - 读取结果保存较长正文与 `evidence`，引用只能使用已读取正文。
- `backend/apps/agents/web_pages.py`
  - 保留正文读取接口兼容性，并收集正文链接元数据。
- `backend/apps/agents/research_answer.py`
  - 明确要求模型只能引用已保存 evidence 中的实际句子，不得从摘要或记忆补写原文。
- `backend/apps/agents/services.py`
  - 将研究诊断写入 retrieval trace 的 `scope_snapshot.research_diagnostics`，与消息和 trace 关联。
- `frontend/packages/api-client/src/types.ts`、`frontend/apps/student-web/src/components/course-agent.tsx`
  - 展示“搜索成功但正文/引用未核实”等状态，避免把非完整成功显示成已读取。
- 回归测试：搜索无关结果改写、搜索超时/失败、正文读取失败、DSML 防外显、指导答案泄露多次生成及保存/发布边界。

## 检查结果

- Python：`87 passed`：agents 搜索/研究协议、实验隐私、实验端到端测试。
- `python -m compileall -q backend/apps/agents` 通过。
- `git diff --check` 通过。
- 前端类型检查未执行：独立工作树没有 `frontend/node_modules`；未把该项误报为通过。
- 真实联网探针：当前机器的 Bing/Baidu 响应有无关/不稳定结果；修复后会记录失败或无相关结果，不伪造来源。当前代码未部署。

## 浏览器证据

本次只读核对了实际部署基线，未修改服务器：

- `outputs/r7-fix-20261208/deployed-health.json`：学生端健康接口 200，服务器自报 `0.15.0-p15 / v2-p15 / 1bebbfd63fa49762cc66dfaf0745edfe07fa1445`，trace `d5944828eac084564fb065bac51aa72b`。
- `outputs/r7-fix-20261208/deployed-baseline.png`、`.txt`：实际登录学生页面截图和可访问性文本。
- `outputs/r7-fix-20261208/assistant-deployed.png`、`.txt`：实际部署学习助手入口基线。

这些是部署前/未部署修复代码的基线，不能作为修复已部署的证据。

## 下一轮部署与回归

部署本分支后，测试聊天需要在实际浏览器中重新验证：

1. 不提供 URL，提问 Python `sorted()` 稳定性；保存消息、trace、搜索诊断和截图。必须发现官方具体 Sorting Techniques 页面，读取正文，返回标题、可点击 URL 和正文中的稳定性原句。
2. 对零结果、认证失败、超时、解析失败、正文读取失败分别核对诊断状态及学生提示；不得显示 DSML/calls/invoke/read_web_page 原始协议。
3. 用已知“正确答案均为 A、B”样本至少多次生成，检查原始生成、保存、发布和学生可见内容；教师答案与解析仍应保留在私有字段。
4. 记录部署后端提交、三端前端独立构建身份、真实响应、trace 和截图。不要用本地 HEAD 或本工作树样例代替部署证据。

本次没有部署、修改服务器配置、合并 PR、推送 main/master，也未处理资源调度、Docker 或容器回收。

## PR #91 CI 修正（2026-12-08）

- 失败运行 `47965251327`：代码规范检查失败；云端单元测试、依赖锁校验成功，构建任务被跳过。
- 用 CI 相同的 Ruff 0.13.1 在本地复现 14 项违规：I001 导入空行、E301/E305 空行和 E501 超过 100 字符的行。修复只调整换行和空行，不修改搜索业务行为或 CI 规则。
- 同时补跑前端检查，发现成功响应测试样本未提供新增的 `citation_status=SUPPORTED`；更新样本并添加缺失状态、UNSUPPORTED 两项回归，保持无正文依据时不能宣称已读取的行为。
- 修正后本地全库 `ruff check .` 通过；后端相关测试 87 项通过；前端相关测试 16 项通过；三端类型检查和三端生产构建通过；`git diff --check` 通过。
- 本地执行 CI 的脚本单元测试在 Windows 缺少 Linux `fcntl` 模块，不能在本机完整运行，需以更新提交后的 Linux CI 结果为准；没有修改部署脚本或运行实际部署。
