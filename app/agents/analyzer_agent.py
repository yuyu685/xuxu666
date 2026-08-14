"""深度分析 Agent — 6 维度竞品分析。

使用 RAG 增强（从 Qdrant 检索行业报告作为背景知识），
通过 PydanticOutputParser 校验确保输出符合 AnalysisResult Schema，
支持基于 LangGraph MemorySaver 的多轮追问。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.output_parsers import PydanticOutputParser
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent

from app.prompts.analyzer_prompt import ANALYZER_SYSTEM_PROMPT, ANALYZER_TASK_TEMPLATE
from app.schemas.response import AnalysisResult
from app.tools import create_knowledge_base_tool

logger = logging.getLogger(__name__)


class AnalysisError(Exception):
    """分析失败（重试耗尽后抛给编排器，避免生成空壳报告）。"""


class AnalyzerAgent:
    """深度分析 Agent。

    负责对采集到的竞品数据执行 6 维度深度分析：
    1. 产品功能对比矩阵
    2. 定价策略分析
    3. 用户口碑情感分析
    4. SWOT 分析
    5. 差异化机会识别
    6. 行动建议

    Usage:
        parser = PydanticOutputParser(pydantic_object=AnalysisResult)
        agent = AnalyzerAgent(llm=llm, output_parser=parser)
        result: AnalysisResult = await agent.analyze(collected_data={...}, focus="...")
    """

    def __init__(
        self,
        llm: BaseChatModel,
        output_parser: PydanticOutputParser | None = None,
    ) -> None:
        """初始化分析 Agent。

        Args:
            llm: LangChain BaseChatModel 实例。
            output_parser: PydanticOutputParser 实例，默认使用 AnalysisResult Schema。
        """
        self.llm = llm
        self.output_parser = output_parser or PydanticOutputParser(
            pydantic_object=AnalysisResult
        )
        self._memory = MemorySaver()
        self._agent = None

    def _build_agent(self) -> Any:
        """构建 LangGraph ReAct Agent（含知识库检索工具）。"""
        if self._agent is None:
            tools = [create_knowledge_base_tool()]

            # 将 output parser 的格式说明注入 system prompt
            format_instructions = self.output_parser.get_format_instructions()
            enhanced_prompt = (
                ANALYZER_SYSTEM_PROMPT
                + "\n\n## 输出格式要求\n"
                + format_instructions
            )

            self._agent = create_react_agent(
                model=self.llm,
                tools=tools,
                prompt=enhanced_prompt,
                checkpointer=self._memory,
            )
        return self._agent

    async def analyze(
        self,
        collected_data: dict[str, Any],
        focus: str = "全方位分析",
        thread_id: str | None = None,
    ) -> AnalysisResult:
        """执行深度分析。

        Args:
            collected_data: 采集阶段产出的数据 {竞品名: {...}}。
            focus: 用户指定的分析重点。
            thread_id: 多轮对话的线程 ID（用于 MemorySaver 状态恢复）。

        Returns:
            AnalysisResult: 通过 Pydantic 校验的结构化分析结果。

        Raises:
            ValueError: LLM 输出无法解析为 AnalysisResult。
        """
        logger.info("Starting analysis, focus=%s, competitors=%d", focus, len(collected_data))

        # 第 0 步：检索行业背景知识 + 历史分析（供增量对比）
        industry_context = await self._retrieve_industry_context(
            focus=focus,
            competitor_names=list(collected_data.keys()),
        )
        previous_analysis = await self._retrieve_previous_analysis(
            list(collected_data.keys())
        )

        # 构建分析任务
        task_message = ANALYZER_TASK_TEMPLATE.format(
            focus=focus,
            collected_data=json.dumps(collected_data, ensure_ascii=False, indent=2),
            industry_context=industry_context,
        )

        # R3.2：把历史分析注入到任务前，让 LLM 与上次对比、突出增量变化
        if previous_analysis:
            task_message = (
                "## 📋 历史分析（与本次对比，突出增量变化）\n"
                "以下是这些竞品**上一次**分析的关键数据。请在本次分析中与之对比，"
                "在 overview 和 feature_comparison 中明确指出：新增/变化的功能、价格调整、"
                "口碑变化等增量信息；如无明显变化，注明'与上次基本一致'。\n\n"
                f"{previous_analysis}\n\n---\n\n" + task_message
            )

        agent = self._build_agent()
        config = {"configurable": {"thread_id": thread_id or "default"}}

        # 瞬时错误（模型连接/输出解析）自动重试，重试耗尽后抛 AnalysisError，
        # 由编排器把任务标记为失败（避免生成 feature_comparison 为空的空壳报告）
        max_attempts = 3
        last_error: Exception | None = None
        for attempt in range(1, max_attempts + 1):
            try:
                result = await agent.ainvoke(
                    {"messages": [("user", task_message)]},
                    config=config,
                    recursion_limit=30,
                )

                # 提取最终输出
                messages = result.get("messages", [])
                raw_output = ""
                for msg in reversed(messages):
                    if hasattr(msg, "content") and msg.type == "ai":
                        raw_output = msg.content
                        break

                # 通过 PydanticOutputParser 解析
                parsed = await self.output_parser.ainvoke(raw_output)
                logger.info("Analysis completed successfully")
                return parsed

            except Exception as exc:
                last_error = exc
                logger.warning("Analysis attempt %d/%d failed: %s", attempt, max_attempts, exc)
                if attempt < max_attempts:
                    await asyncio.sleep(1.5 * attempt)  # 指数退避

        raise AnalysisError(str(last_error)) from last_error

    async def follow_up(
        self,
        question: str,
        thread_id: str,
    ) -> str:
        """对已有分析进行多轮追问。

        Args:
            question: 用户的追问内容。
            thread_id: 历史对话的线程 ID。

        Returns:
            str: Agent 的回复文本。
        """
        logger.info("Follow-up question (thread=%s): %s", thread_id, question)
        agent = self._build_agent()
        config = {"configurable": {"thread_id": thread_id}}

        result = await agent.ainvoke(
            {"messages": [("user", question)]},
            config=config,
            recursion_limit=15,
        )

        messages = result.get("messages", [])
        for msg in reversed(messages):
            if hasattr(msg, "content") and msg.type == "ai":
                return str(msg.content)

        return "无法生成回复。"

    async def _retrieve_industry_context(
        self,
        focus: str,
        competitor_names: list[str],
    ) -> str:
        """从知识库检索行业背景知识。

        修复两个历史问题:
        1. 多查询结果无去重（同一篇报告被重复注入，浪费 token）
        2. 竞品历史档案只在行业报告为空时才检索（占库 84% 的档案形同死数据）

        现在: 按内容去重 + 相关性阈值过滤 + 历史档案反哺 + 结果数上限。

        Args:
            focus: 分析重点。
            competitor_names: 竞品名称列表。

        Returns:
            str: 格式化的行业背景知识文本。
        """
        try:
            from app.services.vector_store_service import VectorStoreService

            vector_service = VectorStoreService()
            await vector_service.ensure_collection()

            SCORE_THRESHOLD = 0.5   # 低于此相关性分数的结果不注入
            MAX_SNIPPETS = 6        # 控制上下文长度，避免灌入过多

            snippets: list[tuple[float, str]] = []
            seen: set[str] = set()

            def _add(score: float, snippet: str) -> None:
                """本地侧阈值过滤 + 去重（search 侧阈值之外的双保险）。"""
                if score < SCORE_THRESHOLD:
                    return
                key = snippet[:80]
                if key in seen:
                    return
                seen.add(key)
                snippets.append((score, snippet))

            # 1. 行业报告检索（按竞品与侧重两个维度，去重 + 阈值）
            queries = [
                f"{' '.join(competitor_names)} 行业分析 市场趋势",
                f"{focus} 竞品分析 最佳实践",
            ]
            for query in queries:
                results = await vector_service.search(
                    query=query,
                    top_k=3,
                    filters={"source": "industry_report"},
                    score_threshold=SCORE_THRESHOLD,
                )
                for r in results:
                    payload = r.get("payload", {})
                    snippet = payload.get("content", "")[:500]
                    if snippet:
                        _add(r.get("score", 0.0), f"[{payload.get('title', '行业报告')}] {snippet}")

            # 2. 竞品历史档案反哺：该竞品被再次分析时，检索上次采集的档案
            for name in competitor_names:
                results = await vector_service.search(
                    query=f"{name} 竞品分析 功能 定价 口碑",
                    top_k=2,
                    filters={"source": "competitor_profile", "competitor_name": name},
                    score_threshold=SCORE_THRESHOLD,
                )
                for r in results:
                    payload = r.get("payload", {})
                    snippet = payload.get("content", "")[:400]
                    if snippet:
                        _add(r.get("score", 0.0), f"[{name} 历史档案] {snippet}")

            if not snippets:
                return "（无相关行业背景知识）"

            # 按相关性得分降序，只保留前 MAX_SNIPPETS 条
            snippets.sort(key=lambda x: x[0], reverse=True)
            selected = snippets[:MAX_SNIPPETS]

            context = "\n\n".join(s for _, s in selected)
            logger.info("Retrieved industry context: %d unique snippets", len(selected))
            return context

        except Exception as exc:
            logger.warning("Failed to retrieve industry context: %s", exc)
            return f"（知识库检索暂时不可用: {exc}）"

    async def _retrieve_previous_analysis(self, competitor_names: list[str]) -> str:
        """检索这些竞品最近一次的历史分析（R3.2 增量对比用）。

        Args:
            competitor_names: 竞品名称列表。

        Returns:
            str: 历史分析要点 JSON 字符串；无历史或失败返回空串。
        """
        try:
            import json

            from app.database import async_session_factory
            from app.models.report import Report
            from sqlalchemy import desc, select

            async with async_session_factory() as session:
                result = await session.execute(
                    select(Report).order_by(desc(Report.created_at)).limit(30)
                )
                reports = result.scalars().all()

            previous: list[dict] = []
            matched: set[str] = set()
            for r in reports:  # 从新到旧，每个竞品取最近一份
                sd = r.structured_data or {}
                names = [p.get("competitor_name") for p in (sd.get("pricing_analysis") or [])]
                for comp in competitor_names:
                    if comp in names and comp not in matched:
                        matched.add(comp)
                        pricing = sd.get("pricing_analysis") or []
                        first_plans = pricing[0].get("plans") if pricing else []
                        previous.append({
                            "competitor": comp,
                            "report_date": str(r.created_at)[:10],
                            "pricing_plans": [
                                {"plan": p.get("name"), "price": p.get("price")}
                                for p in first_plans
                            ][:5],
                            "feature_count": len(sd.get("feature_comparison") or []),
                            "overview": (sd.get("overview") or "")[:200],
                        })

            return json.dumps(previous, ensure_ascii=False) if previous else ""
        except Exception as exc:
            logger.warning("Failed to retrieve previous analysis: %s", exc)
            return ""
