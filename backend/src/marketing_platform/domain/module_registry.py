from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ModuleDefinition:
    key: str
    display_name: str
    purpose: str


MODULES = (
    ModuleDefinition("source", "来源接入", "文件、表单、API、网页和平台来源的统一入口"),
    ModuleDefinition("channel", "渠道连接", "小红书、抖音、快手、知乎、B站、微博及自有渠道"),
    ModuleDefinition("listen", "监听采集", "查询、链接、作者、评论、回复和历史数据"),
    ModuleDefinition("insight", "洞察分析", "意图、情绪、缺口、趋势和异常识别"),
    ModuleDefinition("knowledge", "产品知识库", "产品事实、文档、词法、向量、混合检索和图谱"),
    ModuleDefinition("ai", "AI 决策", "模型路由、工具、结构化抽取和多角色代理"),
    ModuleDefinition("lead", "线索管理", "筛选、角色识别、匹配、评分、评论线索和企业雷达"),
    ModuleDefinition("crm", "客户关系", "客户档案、联系人、商机、任务、报价、合同和收入"),
    ModuleDefinition("chat", "全渠道接待", "问答、收件箱、留资、FAQ 和人工接管"),
    ModuleDefinition("studio", "内容工作室", "选题、文案、图片、视频、剪辑、数字人和变体"),
    ModuleDefinition("publish", "内容发布", "矩阵发布、定时、批量、评论、私信和群发"),
    ModuleDefinition("journey", "营销旅程", "分群、培育、邮件、回访、唤回和 A/B 测试"),
    ModuleDefinition("ads", "广告与预算", "广告计划、预算预留、投放、归因和对账"),
    ModuleDefinition("geo", "GEO 与搜索", "AI 问答可见性、引用、排名、准确度和推荐"),
    ModuleDefinition("flow", "可视化流程", "流程画布、运行、模板、审批、MCP 和自然语言命令"),
    ModuleDefinition("device", "设备协同", "设备池、手机执行、人机接管、SOP 和设备回执"),
    ModuleDefinition("report", "报表归因", "漏斗、内容、收入、反馈、导出和经营报表"),
    ModuleDefinition("bridge", "生态桥接", "Langflow、Mautic、WeKnora、Sondara 等可选集成"),
)
