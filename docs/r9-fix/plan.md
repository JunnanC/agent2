# R9 技术设计

- research_evidence 解析逐行引用/来源条目，校验元数据而非将标题当正文。
- CourseResearch 保存明确授权课程候选，不再用 offset 豁免；各引用按自身编号查正文，网页支持状态只统计网页。
- research_answer 与 services 使用同一校验结果；序列化保留课程编号，未经验证编号不能产生 CITED。
- draft_constraints 采用有限、保守的规则解析：逐子句、显式题号、否定示例、数量关系、明确覆盖；不支持或矛盾返回可理解错误。
- design_views 将历史与本次要求传入校验，完整重生成一次；不修改首稿答案。
