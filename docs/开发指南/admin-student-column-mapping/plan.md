# 技术设计

## 数据流
上传 → 管理端预览 API → 选择 sheet_index/header_row/column_mapping → 原文件重新校验 → 幂等创建 → 返回 rows 与 activation_excel → 浏览器下载。

## 实现
- student_imports.py 统一有界读取、预览、位置映射及 Excel 输出，使用现有 openpyxl。
- column_mapping 为 student_number/display_name/class_name 到零基列号的映射；header_row 为 1 基行号。解析后 CSV 保留原始文件行号。
- StudentAccountActivation 保存学生、创建管理员、随机 nonce、有效期、专业班级；独立于课程，复用已有激活入口。签名区分课程码和平台码，激活原子校验学生及密码状态。
- 新 UI 传 activation_required=true；历史 initial_password/四列调用仍支持。成功结果和 Excel 经现有幂等响应重放。
- 前端沿用现有管理页字体、配色、表单和响应式表格。字段映射与前五行预览直接显示，导出失败时保留结果及重新下载按钮。
