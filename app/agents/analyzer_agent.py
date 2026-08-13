"""深度分析 Agent — 6 维度竞品分析。

使用 RAG 增强（从 Qdrant 检索行业报告作为背景知识），
通过 PydanticOutputParser 校验确保输出符合 AnalysisResult Schema，
支持基于 LangGraph MemorySaver 的多轮追问。
"""

from __future__ import annotations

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

        # 第 0 步：检索行业背景知识
        industry_context = await self._retrieve_industry_context(
            focus=focus,
            competitor_names=list(collected_data.keys()),
        )

        # 构建分析任务
        task_message = ANALYZER_TASK_TEMPLATE.format(
            focus=focus,
            collected_data=json.dumps(collected_data, ensure_ascii=False, indent=2),
            industry_context=industry_context,
        )

        agent = self._build_agent()
        config = {"configurable": {"thread_id": thread_id or "default"}}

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
            logger.error("Analysis failed: %s", exc)
            # 尝试返回一个错误标记的结果
            return AnalysisResult(
                overview=f"分析过程中出现错误: {exc}",
                data_sources=[],
            )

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

            # 多维度检索
            queries = [
                f"{' '.join(competitor_names)} 行业分析 市场趋势",
                f"{focus} 竞品分析 最佳实践",
                "SaaS 行业报告 市场规模 2024",
            ]

            all_results: list[str] = []
            for query in queries:
                results = await vector_service.search(
                    query=query,
                    top_k=3,
                    filters={"source": "industry_report"},
                )
                for r in results:
                    payload = r.get("payload", {})
                    snippet = payload.get("content", "")[:500]
                    if snippet:
                        all_results.append(
                            f"[{payload.get('title', '未知报告')}] {snippet}"
                        )

            if not all_results:
                # 行业报告不足时，也尝试检索竞品历史数据
                for name in competitor_names:
                    results = await vector_service.search(
                        query=f"{name} 竞品分析",
                        top_k=2,
                        filters={"source": "competitor_profile"},
                    )
                    for r in results:
                        payload = r.get("payload", {})
                        snippet = payload.get("content", "")[:300]
                        if snippet:
                            all_results.append(f"[{name} 历史数据] {snippet}")

            context = "\n\n".join(all_results) if all_results else "（无相关行业背景知识）"
            logger.info("Retrieved industry context: %d snippets", len(all_results))
            return context

        except Exception as exc:
            logger.warning("Failed to retrieve industry context: %s", exc)
            return f"（知识库检索暂时不可用: {exc}）"
