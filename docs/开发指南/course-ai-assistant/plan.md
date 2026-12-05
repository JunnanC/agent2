# 课程助手 Plan

教师 CourseLayout 接入 CourseAgentSettings，封装现有 agent-profiles、agent-options、evaluate/activate/retire、eval-runs 端点。界面按创建→检查→开启展示状态，轮询检查任务，重载后从 profile.last_eval_run_id 恢复检查结果；全部检查结果通过后启用，后端仍最终检查完整配置快照。

后端 options 提供平台已配置 AI 模型对应的 ModelRoute（仅包含模型元数据，沿用已有停用状态），按全局 AI_* 配置建立，不读取或返回密钥。学生没有活动配置时仍保持 404 语义，前端转换为可操作提示；没有 task 的会话仅选择课程问答模式。can_start_session 同步检查配置是否停用。

assessment_data 返回所属 course_id，Assessment 类型同步增加该字段，答题工作台直接接入 CourseAgent(taskId, courseId)。课程页已有实验入口不变。教师/学生 UI 继续沿用现有弹窗、按钮及浮动对话面板，不修改整体风格。

检查兼容性：未配置知识库的纯问答配置，引用检查验证模型没有声明可靠课程来源；配置了知识库仍要求索引来源。平台基线的外部模型延迟按已批准路由的 timeout 检查，本地模型及课程自定义延迟要求保持原阈值。检查仍调用选定模型并记录每项结果，不自动通过失败项。

平台基线的 suite 不绑定单个课程，教师读取检查结果时同时允许 profile.course 属于当前已授权课程的任务；仍校验课程管理权限，不能据此读取其他课程任务。
