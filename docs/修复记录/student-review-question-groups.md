# 学生回看答卷按题型分组

验证日期：2026-12-06。

## 问题

先由 AI 生成 5 道选择题、2 道编程题，再从文件追加 3 道选择题、2 道编程题，接口会保留 1–12 的来源顺序。作答页分别筛选题型，回看页和首页“全部实验”的题目弹窗却直接遍历原数组，所以截止及发布成绩后又出现选择题、编程题交错排列。

## 修改

- `groupAssessmentQuestions` 对接口题目作稳定分组：单选和多选都归入选择题，编程题独立归组；保持各组内的原始相对顺序。
- `AssessmentReview`（实验详情及只读答卷共用）和 `ExperimentReviewDialog` 共用分组逻辑。
- 每组显示题型和数量，各组从第 1 题编号。空题型不显示分组。
- 分组仅改变展示：原题 ID、正式作答、题目分数、评测代码与 AI 解析调用继续使用原始题目 ID。
- 本例结果为选择题 8 道（原 1、2、3、4、5、8、9、10）和编程题 4 道（原 6、7、11、12）。

## 已执行验证

- 新增 4 项组件回归，修改前全部失败，修改后通过。覆盖两个入口的 12 题混排场景、组内编号和顺序、单选及多选归组、只有编程题时隐藏空分组。
- 对重编号后的选择题第 8 题、编程题第 3 题调用 AI 解析，分别核对原题 ID 为 `q-10`、`q-11`。选择题的原选择与原分数仍正确。
- 更新首页弹窗测试，连同 assessment、task-detail、home、参考代码组件共 37 项测试通过。
- 学生端生产构建、TypeScript 与变更文件 ESLint 通过；构建仍有已有的代码编辑器大分包提示。
- 使用 ego-browser 操作生产构建及固定 API 响应夹具，在只读答卷和“全部实验”弹窗实际核对 8 道选择题、4 道编程题及编号；实际点击重编号后的题目，确认请求指向原题 ID。
- 手机 390 像素视口回看弹窗显示正常，无页面水平溢出。参考代码保持深色背景与浅色文字可见。

浏览器夹具仅提供确定的试卷、作答和解析响应，本次未调用真实 AI 服务、未修改生产数据或远端部署。截图和脚本保存在本机 `.tmp/review-question-groups-20261206/`。

```powershell
# frontend/ 下执行
npm test -- --run apps/student-web/src/components/review-question-groups.test.tsx apps/student-web/src/pages/home.test.tsx apps/student-web/src/pages/task-detail.test.tsx apps/student-web/src/pages/assessment.test.tsx apps/student-web/src/components/answer-explanation.test.tsx
npm run build:student
npx tsc -p apps/student-web --noEmit
npx eslint apps/student-web/src/lib/assessment-questions.ts apps/student-web/src/components/assessment-review.tsx apps/student-web/src/components/experiment-review-dialog.tsx apps/student-web/src/components/review-question-groups.test.tsx apps/student-web/src/pages/home.test.tsx
```

## 部署

同步源码后重建前端镜像并替换 nginx 容器，已有试卷回看即按新分组显示。无需数据库迁移。

```powershell
docker compose build nginx
docker compose --profile runtime up -d --no-build nginx
```
