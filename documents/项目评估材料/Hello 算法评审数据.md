# Hello 算法评审数据

本地课程 **Hello 算法：数据结构与算法（Java）** 已新增三组演示实验。每道编程题有 2 条公开样例和 6 条隐藏用例。6 个已入课的演示学生各收到 3 项新任务，共 18 项。

| 实验 | 教材章节 | 公开样例 | 评审重点 |
| --- | --- | --- | --- |
| 实验六 · 二分查找重复值边界 | §10.2–10.3 二分查找插入点与边界 | 数组 `[1, 4, 4, 4, 8, 9]`，目标值 `4`，输出 `1 3` | 空数组、全部相等、首尾重复、整数上界。Java 容器已有全通过、答案错误、编译错误三种判题结果。 |
| 实验七 · 0-1 背包与贪心反例 | §14.4 0-1 背包，结合 §15.2 分数背包对照 | 容量 `50`，物品（重量，价值）为 `(10,60)`、`(20,100)`、`(30,120)`，输出 `220` | 选择题和编程题自动评分，Word 报告人工评阅。已有 3 份选择题答卷、2 份待批报告和 1 份带正文批注的已评分报告。 |
| 实验八 · 回溯去重与子集计数 | §13.3 子集和问题 | 输入 `[3, 1, 2, 2, 4]`、目标和 `5`，输出 `3` | 观察定时开放状态。用例覆盖同层去重、跨层选择相同值、空组合和无解。 |

## 现场演示

1. 用 `demo-teacher-01` 登录教师端。打开实验七的「实验报告」，查看待批阅和已批阅记录。已批记录是 `demo-student-001` 的报告，得分 36/40，可展开正文批注和下载原件。切换到「学生答卷」可查看客观题答卷。 [实验七·报告评审](http://teacher.localhost:8080/courses/01M7Q5CRBZ9NGW4Y4BAWFGNVH8/publishing/01M88V15NWYSPAPQ63A7ZS8X7N/reviews?tab=reports)
2. 用演示学生登录学生端。实验六中，`demo-student-001` 已通过 8/8 用例，`demo-student-002` 的草稿可复现答案错误（2/8），`demo-student-003` 的草稿可复现编译错误。用后两个账号打开答题页，点击「最终运行」查看反馈。 [学生端·实验列表](http://student.localhost:8080/experiments)
3. 本批次实验八于 **11 月 28 日 15:51（北京时间）**开放。开放前可从学生实验列表核对任务状态。

## 重新导入

在工作区根目录运行以下命令。当前脚本基于现有 Java 演示课程、账号和评测镜像，已导入的实验按标题复用。

```powershell
docker cp scripts/dev/seed-hello-algo-review.py edu-platform-p14-runtime-worker:/tmp/seed-hello-algo-review.py
docker exec edu-platform-p14-runtime-worker python manage.py shell -c 'import runpy; runpy.run_path("/tmp/seed-hello-algo-review.py", run_name="__main__")'
```
