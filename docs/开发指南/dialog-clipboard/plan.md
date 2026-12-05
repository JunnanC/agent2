# 弹窗复制修复 Plan

把 copyText 移到 @edu/ui 的独立 clipboard.ts 并导出；教师旧路径保留转导出。安全 API 可用时尝试 writeText，失败后调用同步回退；无 API 时直接同步回退，保持点击手势。

回退节点优先放到当前焦点所在的 native dialog 或 ARIA 弹窗，找不到则使用最后一个打开的 native dialog，再退回 body。设置可聚焦、可选择的隐藏 textarea，focus + select + setSelectionRange 后 execCommand('copy')；finally 清理并恢复原焦点和选区。只在浏览器报告写入成功时反馈成功。

管理员 CourseImport 添加按行复制按钮与无秘密值的状态提示；教师课程邀请码继续调用同一方法。共享测试覆盖弹窗、回退拒绝、现代 API、焦点恢复；组件测试覆盖管理员按钮反馈；局域网 HTTP 用生产构建及系统剪贴板对比验收。
