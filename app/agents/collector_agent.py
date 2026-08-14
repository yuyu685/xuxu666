"""数据采集 Agent — 并发采集竞品多源数据。

使用 LangChain Tool Calling 架构，集成 Firecrawl / Tavily / App Store 三大数据源。
支持最多 5 个竞品并发采集 (asyncio.gather)。
采集结果存入 PostgreSQL 的 raw_data 表，同时写入 Qdrant 向量库。
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from langchain_core.language_models import BaseChatModel
from langgraph.prebuilt import create_react_agent

from app.prompts.collector_prompt import COLLECTOR_SYSTEM_PROMPT, COLLECTOR_TASK_TEMPLATE
from app.tools import (
    create_app_review_tool,
    create_firecrawl_crawl_tool,
    create_firecrawl_extract_tool,
    create_firecrawl_image_tool,
    create_web_fetch_tool,
    create_knowledge_base_tool,
    create_tavily_search_tool,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 并发控制
# ---------------------------------------------------------------------------
_MAX_CONCURRENT = 5  # 最多同时采集 5 个竞品
_semaphore = asyncio.Semaphore(_MAX_CONCURRENT)


def sanitize_focus(focus: str) -> str:
    """清洗用户输入的分析重点，降低 prompt 注入风险。

    单行化 + 长度截断，移除换行与多余空白，避免恶意多行内容注入提示词指令。
    """
    if not focus or not focus.strip():
        return "全方位分析"
    # 单行化：换行/制表符 → 空格
    focus = " ".join(focus.split())
    return focus[:200]


# ---------------------------------------------------------------------------
# CollectorAgent
# ---------------------------------------------------------------------------


class CollectorAgent:
    """数据采集 Agent。

    对每个竞品并发调用 Firecrawl / Tavily / App Store 工具，
    采集公司信息、产品功能、定价、用户口碑、最新动态五类数据。

    Usage:
        agent = CollectorAgent(llm=llm)
        results = await agent.collect(competitors=[...], focus="定价分析")
    """

    def __init__(self, llm: BaseChatModel) -> None:
        """初始化采集 Agent。

        Args:
            llm: LangChain BaseChatModel 实例（由 llm_service 提供）。
        """
        self.llm = llm
        self._tools: list | None = None

    def _build_tools(self) -> list:
        """构建工具列表（延迟创建，避免循环依赖）。

        单页抓取用 create_web_fetch_tool()：Firecrawl 为主、Tavily 自动备用，
        避免 Firecrawl 额度用尽时采集中断。
        """
        if self._tools is None:
            self._tools = [
                create_web_fetch_tool(),
                create_firecrawl_crawl_tool(),
                create_firecrawl_extract_tool(),
                create_firecrawl_image_tool(),
                create_tavily_search_tool(),
                create_app_review_tool(),
                create_knowledge_base_tool(),
            ]
        return self._tools

    async def collect(
        self,
        competitors: list[dict[str, str]],
        focus: str = "全方位分析",
    ) -> dict[str, Any]:
        """对竞品列表执行并发数据采集。

        Args:
            competitors: 竞品列表 [{"name": "...", "url": "..."}, ...]。
            focus: 用户指定的分析重点，用于调整采集策略。

        Returns:
            dict: {
                "collected_data": {竞品名: 采集数据},
                "errors": {竞品名: 错误信息},
                "data_sources": [所有来源 URL],
            }
        """
        # 清洗用户输入，防 prompt 注入
        focus = sanitize_focus(focus)
        logger.info(
            "Starting collection for %d competitor(s), focus=%s",
            len(competitors),
            focus,
        )

        # 并发采集（信号量限流）
        tasks = [self._collect_one(c, focus) for c in competitors]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # 汇总结果
        collected: dict[str, Any] = {}
        errors: dict[str, str] = {}
        all_sources: list[str] = []

        for competitor, result in zip(competitors, results):
            name = competitor["name"]
            if isinstance(result, Exception):
                logger.error("Collection failed for %s: %s", name, result)
                errors[name] = str(result)
            elif isinstance(result, dict) and result.get("error"):
                # _do_collect_one 捕获异常后返回带 error 键的 dict，同样视为失败，
                # 不能让错误数据混入 collected_data 污染下游分析
                logger.error("Collection failed for %s: %s", name, result["error"])
                errors[name] = str(result["error"])
            else:
                collected[name] = result
                sources = result.get("data_sources", []) if isinstance(result, dict) else []
                all_sources.extend(sources)

        # 存入数据库和向量库
        await self._persist_results(competitors, collected, errors)

        logger.info(
            "Collection completed: %d success, %d failed",
            len(collected),
            len(errors),
        )

        # 数据质量评估：供下游明确知道哪些维度数据不足
        from app.services.data_quality import assess_collection_quality

        data_quality = assess_collection_quality(collected)
        if data_quality.get("insufficient"):
            logger.warning(
                "Data quality insufficient for: %s (overall=%s%%)",
                data_quality["insufficient"],
                data_quality.get("overall"),
            )

        return {
            "collected_data": collected,
            "errors": errors,
            "data_sources": list(set(all_sources)),
            "data_quality": data_quality,
        }

    async def _collect_one(
        self,
        competitor: dict[str, str],
        focus: str,
    ) -> dict[str, Any]:
        """采集单个竞品的数据（信号量保护）。"""
        async with _semaphore:
            return await self._do_collect_one(competitor, focus)

    async def _do_collect_one(
        self,
        competitor: dict[str, str],
        focus: str,
    ) -> dict[str, Any]:
        """执行单个竞品的完整采集流程（内部方法）。"""
        name = competitor["name"]
        url = competitor["url"]
        logger.info("Collecting data for: %s (%s)", name, url)

        # 构建 LangGraph ReAct Agent
        tools = self._build_tools()
        agent = create_react_agent(
            model=self.llm,
            tools=tools,
            prompt=COLLECTOR_SYSTEM_PROMPT,
        )

        # 格式化任务
        task_message = COLLECTOR_TASK_TEMPLATE.format(
            competitors_json=json.dumps([competitor], ensure_ascii=False, indent=2),
            focus=focus,
        )

        # 执行 Agent
        try:
            result = await agent.ainvoke(
                {"messages": [("user", task_message)]},
                config={"recursion_limit": 40},
            )

            # 提取最后一条 AI 消息的内容
            messages = result.get("messages", [])
            last_ai_message = ""
            for msg in reversed(messages):
                if hasattr(msg, "content") and msg.type == "ai":
                    last_ai_message = msg.content
                    break

            # 尝试解析 JSON 输出
            parsed = self._parse_collection_output(last_ai_message, competitor)
            # 强制用用户填写的竞品名：Agent 可能改写成"罗技（Logitech）"等全称，
            # 导致报告标题与用户输入不一致，且分析缓存键（按用户输入的名字）对不上
            parsed["competitor_name"] = name
            parsed["data_sources"] = self._extract_urls_from_messages(messages)

            # 确保有产品图片：如果 LLM 没采集到，自动抓取截图
            if not parsed.get("product_images"):
                img_url = await self._capture_product_image(competitor["url"])
                if img_url:
                    parsed["product_images"] = [img_url]
            return parsed

        except Exception as exc:
            logger.error("Agent execution failed for %s: %s", name, exc)
            # 递归上限耗尽 = 数据源反复失败空耗，转成可诊断提示（非代码 bug）
            if "Recursion limit" in str(exc) or "recursion_limit" in str(exc):
                friendly = (
                    "采集失败：目标网站可能为 JS 渲染/反爬，且抓取数据源（Firecrawl/Tavily）"
                    "额度用尽或超限，Agent 反复重试后达上限。建议后续补充可用的抓取数据源。"
                )
            else:
                friendly = str(exc)
            return {
                "competitor_name": name,
                "url": url,
                "collected_at": datetime.now(timezone.utc).isoformat(),
                "error": friendly,
                "data_sources": [],
            }

    @staticmethod
    def _parse_collection_output(
        raw_output: str,
        competitor: dict[str, str],
    ) -> dict[str, Any]:
        """从 Agent 输出中提取 JSON 结果。

        Args:
            raw_output: Agent 最后一条消息的文本内容。
            competitor: 竞品基本信息。

        Returns:
            dict: 解析后的结构化采集数据，解析失败则返回原始文本。
        """
        # 尝试提取 JSON 块
        try:
            # 如果整个输出就是 JSON
            return json.loads(raw_output)
        except (json.JSONDecodeError, TypeError):
            pass

        # 尝试提取 ```json ... ``` 块
        if "```json" in raw_output:
            try:
                start = raw_output.index("```json") + 7
                end = raw_output.index("```", start)
                return json.loads(raw_output[start:end].strip())
            except (ValueError, json.JSONDecodeError):
                pass

        # 解析失败，返回原始文本包装
        return {
            "competitor_name": competitor["name"],
            "url": competitor["url"],
            "collected_at": datetime.now(timezone.utc).isoformat(),
            "raw_text": raw_output,
            "parse_error": "无法解析为 JSON，已保留原始文本",
        }

    @staticmethod
    async def _capture_product_image(url: str) -> str | None:
        """自动抓取竞品首页截图。

        Args:
            url: 竞品网站 URL。

        Returns:
            str | None: 截图 URL，失败返回 None。
        """
        from app.config import settings

        # Firecrawl 禁用（额度用尽等）时跳过截图，不产生噪音报错
        if not settings.firecrawl_enabled:
            return None

        try:
            from firecrawl import V1FirecrawlApp

            client = V1FirecrawlApp(
                api_key=settings.firecrawl_api_key,
                api_url=settings.firecrawl_base_url,
            )
            result = client.scrape_url(url, formats=["screenshot"])
            screenshot_url = ""
            if hasattr(result, "screenshot"):
                screenshot_url = result.screenshot or ""
            elif hasattr(result, "model_dump"):
                screenshot_url = result.model_dump().get("screenshot", "")
            if screenshot_url:
                logger.info("Auto-captured screenshot for %s", url)
                return screenshot_url
        except Exception as exc:
            logger.warning("Failed to capture screenshot for %s: %s", url, exc)
        return None

    @staticmethod
    def _extract_urls_from_messages(messages: list) -> list[str]:
        """从工具调用消息中提取所有访问过的 URL。

        Args:
            messages: Agent 执行过程中的完整消息列表。

        Returns:
            list[str]: 去重后的 URL 列表。
        """
        urls: set[str] = set()
        for msg in messages:
            if hasattr(msg, "additional_kwargs"):
                tool_calls = msg.additional_kwargs.get("tool_calls", [])
                for tc in tool_calls:
                    args = tc.get("function", {}).get("arguments", "")
                    if isinstance(args, str):
                        try:
                            parsed = json.loads(args)
                            url_val = parsed.get("url", "")
                            if url_val:
                                urls.add(url_val)
                        except json.JSONDecodeError:
                            pass
        return list(urls)

    async def _persist_results(
        self,
        competitors: list[dict[str, str]],
        collected: dict[str, Any],
        errors: dict[str, str],
    ) -> None:
        """将采集结果持久化到 PostgreSQL 和 Qdrant。

        Args:
            competitors: 原始竞品输入列表。
            collected: 成功采集的数据。
            errors: 失败的竞品及错误信息。
        """
        try:
            from app.database import async_session_factory

            async with async_session_factory() as session:
                # 将采集数据写入 PostgreSQL
                for comp in competitors:
                    name = comp["name"]
                    data = collected.get(name, {})
                    err = errors.get(name)

                    raw_data = {
                        "competitor": comp,
                        "collected": data if not err else None,
                        "error": err,
                        "collected_at": datetime.now(timezone.utc).isoformat(),
                    }

                    # 导入模型并创建记录
                    from app.models.competitor import Competitor

                    record = Competitor(
                        id=uuid4(),
                        name=name,
                        url=comp.get("url", ""),
                        raw_data=raw_data,
                    )
                    session.add(record)

                await session.commit()
                logger.info("Persisted %d competitor records to DB", len(competitors))

                # 写入 Qdrant 向量库
                await self._upsert_to_qdrant(competitors, collected)

        except Exception as exc:
            logger.error("Failed to persist collection results: %s", exc)

    async def _upsert_to_qdrant(
        self,
        competitors: list[dict[str, str]],
        collected: dict[str, Any],
    ) -> None:
        """将采集数据向量化并写入 Qdrant。

        Args:
            competitors: 竞品列表。
            collected: 采集结果。
        """
        try:
            from app.services.vector_store_service import VectorStoreService

            vector_service = VectorStoreService()
            await vector_service.ensure_collection()

            for comp in competitors:
                name = comp["name"]
                data = collected.get(name)
                if data is None:
                    continue

                doc_id = str(uuid4())
                content = json.dumps(data, ensure_ascii=False)
                metadata = {
                    "source": "competitor_profile",
                    "competitor_name": name,
                    "url": comp.get("url", ""),
                    "collected_at": datetime.now(timezone.utc).isoformat(),
                }

                vector_id = await vector_service.upsert(
                    doc_id=doc_id,
                    content=content,
                    metadata=metadata,
                )
                logger.info("Upserted to Qdrant: %s → %s", name, vector_id)

        except Exception as exc:
            logger.warning("Failed to upsert to Qdrant (non-fatal): %s", exc)
