# 实验助手与返回按钮分开占位

验证日期：2026-12-06。

## 问题及修改

用户截图中实验助手覆盖答题页的返回按钮。此前助手在页面末尾独立悬浮，编程页还有单独的定位规则，页头没有为它保留操作位置。

- 将答题页实验助手移入页头 `assessment-header-actions`，与返回按钮分别占位，以 flex gap 保持间距，窄屏自动换行并靠右排列。
- `CourseAgent` 增加可选的 `header` 位置；其他课程/学习页面继续使用默认悬浮位置。
- 页头助手使用紧凑横排按钮，聊天面板从按钮下方展开。面板宽度适配手机，最大高度根据按钮实际位置计算，并在滚动、窗口缩放时更新。
- 删除编程页旧的独立助手定位；选择题和编程题页使用同一布局。
- 返回链接的路径及离页保存逻辑保持原有行为。

## 验证

- 修改前新增页头操作区回归断言失败，修改后通过。
- 答题、实验详情、首页、助手会话、参考答案及题型分组共 49 项测试通过。
- 学生端生产构建、TypeScript、变更 TS/TSX 文件 ESLint 通过。构建保留已有的编辑器分包大小提示。
- 使用 ego-browser 操作真实生产构建，API 使用确定的试卷、草稿和助手配置响应夹具，未调用真实模型。
- 选择题页在 1440×900、768×900、390×844、320×568 下，分别验证助手展开/收起，共 8 种状态。
- 编程题页在 1440×900、390×844 下，分别验证助手展开/收起，共 4 种状态。
- 每种状态检查按钮矩形不相交、返回链接中心命中链接本身、聊天面板不覆盖返回链接、面板四边位于视口内、页面没有水平溢出。
- 额外实际点击助手展开时的返回链接，确认成功进入实验详情。
- 视觉复查手机截图时发现初版面板向左偏出，已修正操作区靠右及面板宽度，并重新执行全部 12 种状态验证。

浏览器截图、测量 JSON 及脚本保存在本机 `.tmp/assessment-assistant-header-20261206/`，不加入版本库。没有更改远端部署或生产数据。

```powershell
# frontend/ 下运行
npm test -- --run apps/student-web/src/pages/assessment.test.tsx apps/student-web/src/pages/task-detail.test.tsx apps/student-web/src/pages/home.test.tsx apps/student-web/src/components/student-api-ui.test.tsx apps/student-web/src/components/answer-explanation.test.tsx apps/student-web/src/components/review-question-groups.test.tsx
npm run build:student
npx tsc -p apps/student-web --noEmit
npx eslint apps/student-web/src/components/course-agent.tsx apps/student-web/src/pages/assessment.tsx apps/student-web/src/pages/assessment.test.tsx
```

本次为前端变更。同步源码后重建前端镜像并替换 nginx 容器即可生效，无新增数据库迁移：

```powershell
docker compose build nginx
docker compose --profile runtime up -d --no-build nginx
```
