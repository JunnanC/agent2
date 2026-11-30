# 实现方案

保留 StudentJournal 的日程、任务和教学班状态，新增 StudentWeekTimetable 负责星期与节次网格，沿用教师端的布局及配色。日期筛选辅助函数同时供日程与周课表使用，按本地日期计算周一，再使用 UTC 日期差计算教学周以避免夏令时影响。沿用 timetable API，不修改后端。
