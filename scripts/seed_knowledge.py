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
        "title": "2024 全球 SaaS 市场趋势",
        "topic": "SaaS",
        "content": (
            "2024 年全球 SaaS 市场规模预计达到 $300B，年增长率 18%。"
            "AI 驱动的 SaaS 产品增速最快（+45% YoY）。"
            "垂直 SaaS 和 Micro-SaaS 持续崛起，PLG (Product-Led Growth) 成为主流增长模式。"
            "企业客户对 AI 功能的需求从 'Nice to have' 变为 'Must have'。"
            "移动端 SaaS 体验成为新的差异化战场，目前仅 30% 的 SaaS 产品有优秀的移动端体验。"
        ),
    },
    {
        "source": "industry_report",
        "title": "2024 生产力工具市场分析",
        "topic": "生产力工具",
        "content": (
            "Notion、Airtable、Monday、ClickUp 四强格局已形成。"
            "Notion 以 AI 和灵活性领先，Airtable 在数据管理方面更强。"
            "用户对 All-in-one 的需求持续上升，但专业工具仍然有生存空间。"
            "定价模式趋向 Freemium + Per-seat，平均 Plus 套餐价格在 $8-15/user/mo。"
            "用户最看重的功能: AI 助手(67%)、实时协作(61%)、自动化(58%)、模板市场(45%)。"
        ),
    },
    {
        "source": "industry_report",
        "title": "AI 在 SaaS 中的应用趋势 2024",
        "topic": "AI",
        "content": (
            "2024 年约 73% 的 SaaS 产品已集成 AI 功能，较 2023 年的 45% 大幅提升。"
            "AI 功能已成为用户选择 SaaS 工具的 TOP 3 考量因素。"
            "最受欢迎的 AI 功能: 内容生成(82%)、智能搜索(67%)、数据分析(55%)、自动摘要(48%)。"
            "用户愿意为 AI 功能额外支付 20-30% 的溢价。"
            "但 40% 的用户认为当前 AI 功能仍不成熟，主要抱怨: 结果不够准确、速度慢、缺乏上下文理解。"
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
        "title": "Q3 产品战略 — AI 能力升级",
        "department": "Product",
        "content": (
            "Q3 重点方向: 在产品中集成 AI 辅助能力，优先实现智能搜索和内容生成。"
            "目标: 2024 Q4 前达到 Notion AI 80% 的功能覆盖度。"
            "资源: 已组建 5 人 AI 团队，预算 ¥500 万。"
            "风险: LLM API 成本控制、用户数据隐私合规。"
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
