#!/usr/bin/env python3
"""导入行业知识库种子数据 — 将预设的行业报告、竞品档案写入 Qdrant。

用法:
    python scripts/seed_knowledge.py
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")

# =============================================================================
# 种子数据 — 行业背景知识
# =============================================================================

SEED_DOCUMENTS = [
    # ---- 行业报告 ----
    {
        "source": "industry_report",
        "title": "2025-2026 全球 SaaS 市场趋势",
        "topic": "SaaS",
        "content": (
            "2025 年全球 SaaS 市场增速放缓至两位数以下，竞争重心从'功能堆叠'转向'AI 原生与成本效率'。"
            "AI agent（智能体）从附加功能演变为 SaaS 的核心交互层，'对话即产品'成为主流范式。"
            "企业采购决策更看重 ROI 与总拥有成本，纯订阅价格战加剧，按用量计费（usage-based）占比持续上升。"
            "垂直化、场景化 SaaS 依旧有生存空间，但通用平台开始通过 AI agent 整合原本割裂的工作流。"
            "数据合规与私有化部署成为中大型企业采购的硬门槛，API 生态的开放度直接影响选型。"
        ),
    },
    {
        "source": "industry_report",
        "title": "2025-2026 生产力工具市场分析",
        "topic": "生产力工具",
        "content": (
            "生产力工具市场的差异化已从功能覆盖转向'AI agent 能替你完成多少工作'。"
            "文档、表格、项目管理工具的边界被 AI agent 模糊化——用户期望工具能跨应用自动执行任务。"
            "Notion 类 All-in-one 继续整合笔记/文档/知识库，Airtable 类在 AI 自动化与数据可视化上投入。"
            "协作功能（实时协同、异步评论）仍是留存关键，但新增量来自 AI 副驾的'少动手'体验。"
            "定价仍以 Freemium + Per-seat 为主，但开始出现按 agent 调用量计费的混合模式。"
        ),
    },
    {
        "source": "industry_report",
        "title": "AI agent 在 SaaS 中的应用趋势 2025-2026",
        "topic": "AI",
        "content": (
            "2025 年 AI agent 成为 SaaS 标配：多数头部产品提供可自主完成子任务的 agent，而非单一对话助手。"
            "多 agent 协作（规划-执行-校验）框架兴起，但企业落地仍受制于幻觉率、权限边界与审计需求。"
            "大模型推理成本下降使'每任务 agent'规模化成为可能，token 成本从选型障碍变成可控变量。"
            "用户对 AI 的预期已从'能聊'升级为'能闭环完成任务并给出可验证结果'，可解释性与失败降级至关重要。"
            "RAG（检索增强生成）成为企业知识型 agent 的标配底座，知识库质量直接决定 agent 输出质量。"
        ),
    },
    # ---- 竞品档案 ----
    {
        "source": "competitor_profile",
        "title": "Notion 产品档案",
        "competitor_name": "Notion",
        "content": (
            "Notion 成立于 2013 年，总部旧金山，团队 500+，总融资 $275M。"
            "核心产品: All-in-one workspace（文档、Wiki、项目管理、日历）。"
            "2023 年推出 Notion AI，成为 AI-first 生产力工具的标杆。"
            "2024 年发布 Notion Calendar、Notion Projects 等独立模块。"
            "定价: Free → Plus($10/user/mo) → Business($18/user/mo) → Enterprise(定制)。"
            "用户量: 1 亿+，付费用户约 400 万。"
            "主要用户群体: 初创公司、远程团队、个人知识管理。"
        ),
    },
    {
        "source": "competitor_profile",
        "title": "Airtable 产品档案",
        "competitor_name": "Airtable",
        "content": (
            "Airtable 成立于 2012 年，总部旧金山，团队 700+，总融资 $1.3B。"
            "核心产品: Low-code 平台（电子表格-数据库混合体、自动化、Interface Designer）。"
            "2023 年推出 AI 字段和 AI 自动化，但 AI 能力弱于 Notion。"
            "定价: Free → Team($20/user/mo) → Business($45/user/mo) → Enterprise(定制)。"
            "用户量: 5000 万+，付费用户约 150 万。"
            "主要用户群体: 中大型企业的运营和项目管理团队。"
        ),
    },
    # ---- 用户反馈 ----
    {
        "source": "user_feedback",
        "title": "Notion 用户反馈汇总",
        "competitor_name": "Notion",
        "content": (
            "App Store 评分: 4.5/5（5 万+ 评论）。"
            "正面评价主要集中在: 灵活性高、界面美观、模板丰富、AI 功能实用。"
            "负面评价主要集中在: 大数据库时性能下降、移动端体验不如桌面端、离线模式不完善。"
            "G2 评分: 4.6/5，超过 2000 条评论。"
            "ProductHunt: Notion AI 发布时获得 3000+ upvote。"
        ),
    },
    {
        "source": "user_feedback",
        "title": "Airtable 用户反馈汇总",
        "competitor_name": "Airtable",
        "content": (
            "App Store 评分: 4.3/5（3 万+ 评论）。"
            "正面评价: 数据管理能力强、自动化功能丰富、集成生态好。"
            "负面评价: 学习曲线陡峭、按用户定价较贵、移动端功能有限。"
            "G2 评分: 4.5/5，超过 1500 条评论。"
            "社区反馈: 用户希望降低入门门槛和增加 AI 文档能力（对标 Notion AI）。"
        ),
    },
    # ---- 内部文档示例 ----
    {
        "source": "internal_doc",
        "title": "Q3 产品战略 — AI agent 能力升级",
        "department": "Product",
        "content": (
            "Q3 重点方向: 从 AI 副驾升级为可自主执行分析的 AI agent，覆盖从数据采集到报告生成的全链路。"
            "目标: 2026 Q4 前实现'一句话触发、自动完成'的分析体验，让非技术用户也能获得专业竞品洞察。"
            "资源: 已组建 5 人 AI 团队，预算 ¥500 万。"
            "风险: LLM API 成本控制、采集数据源稳定性（外部 API 额度波动）、用户数据隐私合规。"
        ),
    },
]


async def seed() -> int:
    """将种子数据写入 Qdrant。

    Returns:
        int: 成功写入的文档数。
    """
    from app.services.vector_store_service import VectorStoreService

    service = VectorStoreService()
    await service.ensure_collection()

    docs = []
    for item in SEED_DOCUMENTS:
        doc_id = str(uuid4())
        content = item.pop("content")
        docs.append({
            "doc_id": doc_id,
            "content": content,
            "metadata": item,
        })

    count = await service.upsert_batch(docs)
    logger.info("Seeded %d documents to Qdrant", count)

    # 验证
    info = await service.collection_info()
    logger.info("Collection info: %s", info)

    return count


def main() -> None:
    """入口函数。"""
    logger.info("Seeding knowledge base...")
    count = asyncio.run(seed())

    if count > 0:
        logger.info("✅ Knowledge base seeded: %d documents", count)
    else:
        logger.error("❌ Failed to seed knowledge base")
        sys.exit(1)


if __name__ == "__main__":
    main()
