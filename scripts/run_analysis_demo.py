#!/usr/bin/env python3
"""竞品分析演示脚本 — 端到端执行一次完整分析流程。

用法:
    python scripts/run_analysis_demo.py

前置条件:
    - .env 已配置 API Key
    - PostgreSQL / Redis / Qdrant 服务可用
"""

from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%H:%M:%S",
)

# =============================================================================
# 演示配置
# =============================================================================

DEMO_COMPETITORS = [
    {"name": "Notion", "url": "https://www.notion.so"},
    {"name": "Airtable", "url": "https://airtable.com"},
]

DEMO_FOCUS = "AI 功能和定价策略对比"

DEMO_MODEL = "deepseek-v4-flash"  # 使用配置的主模型


async def demo() -> None:
    """执行演示分析流程。"""
    logger.info("=" * 60)
    logger.info("CompetitorRadar 演示 — 开始")
    logger.info("=" * 60)

    from app.agents.orchestrator import CompetitorAnalysisOrchestrator

    orchestrator = CompetitorAnalysisOrchestrator()

    # 步骤 2: 流式执行分析
    logger.info("\n📊 开始分析: %s", DEMO_FOCUS)
    logger.info("   竞品: %s", ", ".join(c["name"] for c in DEMO_COMPETITORS))
    logger.info("   模型: %s\n", DEMO_MODEL)

    last_stage = ""
    async for event in orchestrator.stream(
        competitors=DEMO_COMPETITORS,
        focus=DEMO_FOCUS,
        model_name=DEMO_MODEL,
    ):
        stage = event.get("current_stage", "")
        progress = event.get("progress", 0)
        status = event.get("status", "running")

        # 只在新阶段开始时打印（避免刷屏）
        if stage != last_stage:
            logger.info("   📍 阶段: %s (进度 %.0f%%)", stage, progress)
            last_stage = stage

        # 打印错误
        if event.get("error_message"):
            logger.error("   ❌ 错误: %s", event["error_message"])

    # 步骤 3: 输出结果摘要
    logger.info("\n" + "=" * 60)
    if status == "completed":
        logger.info("✅ 分析完成!")
        report = event.get("report_content", "")
        if report:
            # 打印报告前 500 字符作为预览
            preview = report[:500].replace("\n", "\n   ")
            logger.info("\n📄 报告预览:\n   %s...\n", preview)
            logger.info("   完整报告已保存到数据库\n")
    else:
        logger.error("❌ 分析失败: %s", event.get("error_message", "未知错误"))

    logger.info("=" * 60)
    logger.info("演示结束")


def main() -> None:
    """入口函数 — 检查前置条件后执行演示。"""
    from app.config import settings

    # 前置条件检查
    checks = []

    if "sk-your" in settings.openai_api_key and "sk-your" in settings.deepseek_api_key:
        checks.append("⚠️  LLM API Key 未配置（请编辑 .env 文件）")

    if "fc-your" in settings.firecrawl_api_key:
        checks.append("⚠️  Firecrawl API Key 未配置")

    if "tvly-your" in settings.tavily_api_key:
        checks.append("⚠️  Tavily API Key 未配置")

    if checks:
        logger.warning("前置条件检查:\n")
        for c in checks:
            logger.warning("  %s", c)
        logger.warning("\n请配置 .env 后重试。\n")
        logger.info("跳过实际分析，仅验证模块加载...\n")

        # 验证模块加载
        from app.agents.collector_agent import CollectorAgent
        from app.agents.analyzer_agent import AnalyzerAgent
        from app.agents.report_agent import ReportAgent
        from app.agents.orchestrator import CompetitorAnalysisOrchestrator

        logger.info("✅ 所有 Agent 模块加载正常")
        logger.info("✅ 编排器初始化正常")
    else:
        asyncio.run(demo())


if __name__ == "__main__":
    main()
