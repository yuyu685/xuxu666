"""LangGraph 主编排图 — 竞品分析流程编排。

流程: START → collect → analyze → generate_report → END

特性:
- 每节点内置重试 (max_retries=3)，失败时通过条件路由回环节点自身
- 部分竞品采集失败时继续分析其余竞品，全部失败才进入错误分支
- 图内 checkpoint 使用 MemorySaver（进程内）；任务状态与结果由节点写入 PostgreSQL
- 暴露 stream 接口，实时返回进度
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any, Literal, TypedDict
from uuid import uuid4

from langgraph.checkpoint.memory import MemorySaver
from langgraph.constants import END, START
from langgraph.graph import StateGraph

from app.schemas.response import AnalysisResult

logger = logging.getLogger(__name__)


# =============================================================================
# 状态定义
# =============================================================================


class OrchestratorState(TypedDict, total=False):
    """主编排图的状态 Schema。

    字段贯穿整个分析流程，每个节点读写此状态。
    """

    # 输入
    task_id: str
    competitors: list[dict[str, str]]  # [{"name": "...", "url": "..."}]
    focus: str
    model_name: str

    # 运行时状态
    status: str  # pending / running / completed / failed
    progress: float  # 0.0 ~ 100.0
    current_stage: str  # collect / analyze / report / done

    # 中间结果
    collected_data: dict[str, Any]  # {竞品名: 采集数据}
    collection_errors: dict[str, str]  # {竞品名: 错误信息}
    data_sources: list[str]
    data_quality: dict[str, Any]  # 采集质量评估 {competitors, overall, insufficient}

    # 最终结果
    analysis_result: dict[str, Any] | None  # AnalysisResult.model_dump()
    report_content: str | None
    report_id: str | None

    # 错误
    error_message: str | None

    # 重试计数
    _collect_retries: int
    _analyze_retries: int
    _report_retries: int


# =============================================================================
# 常量
# =============================================================================

MAX_RETRIES = 3
STAGE_PROGRESS_MAP = {
    "init": 0.0,
    "collect": 10.0,
    "collect_done": 50.0,
    "analyze": 55.0,
    "analyze_done": 85.0,
    "report": 90.0,
    "report_done": 100.0,
}


# =============================================================================
# 主编排器
# =============================================================================


class CompetitorAnalysisOrchestrator:
    """竞品分析主编排器。

    封装 LangGraph StateGraph，提供图编译、执行和流式接口。

    Usage:
        orchestrator = CompetitorAnalysisOrchestrator()
        graph = orchestrator.compile()
        async for event in graph.astream(initial_state):
            print(event)
    """

    def __init__(self) -> None:
        """初始化编排器。"""
        self._graph = self._build_graph()
        self._progress_callback: Any = None

    async def _report_progress(self, progress: float, message: str) -> None:
        """调用进度回调（如已注册）。

        Args:
            progress: 进度百分比 0-100。
            message: 阶段描述。
        """
        if self._progress_callback is not None:
            try:
                await self._progress_callback(progress, message)
            except Exception as exc:
                logger.warning("Progress callback failed: %s", exc)

    # -----------------------------------------------------------------------
    # 图构建
    # -----------------------------------------------------------------------

    def _build_graph(self) -> StateGraph:
        """构建 LangGraph StateGraph。

        Returns:
            编译后的 StateGraph。
        """
        builder = StateGraph(OrchestratorState)

        # 注册节点
        builder.add_node("collect", self._collect_node)
        builder.add_node("analyze", self._analyze_node)
        builder.add_node("generate_report", self._report_node)
        builder.add_node("handle_error", self._error_node)

        # 边（每个节点支持回环重试：重试未耗尽时路由回自身）
        builder.add_edge(START, "collect")
        builder.add_conditional_edges(
            "collect",
            self._after_collect,
            {
                "collect": "collect",
                "analyze": "analyze",
                "handle_error": "handle_error",
            },
        )
        builder.add_conditional_edges(
            "analyze",
            self._after_analyze,
            {
                "analyze": "analyze",
                "generate_report": "generate_report",
                "handle_error": "handle_error",
            },
        )
        builder.add_conditional_edges(
            "generate_report",
            self._after_report,
            {
                "generate_report": "generate_report",
                "done": END,
                "handle_error": "handle_error",
            },
        )
        builder.add_edge("handle_error", END)

        return builder.compile(checkpointer=MemorySaver())

    # -----------------------------------------------------------------------
    # 节点实现
    # -----------------------------------------------------------------------

    async def _collect_node(self, state: OrchestratorState) -> dict[str, Any]:
        """数据采集节点（含重试逻辑）。

        调用 CollectorAgent 并发采集所有竞品数据。
        """
        logger.info("[collect] Starting collection for task %s", state.get("task_id"))
        retries = state.get("_collect_retries", 0)
        names = [c["name"] for c in state.get("competitors", [])]
        await self._report_progress(8.0, f"正在采集 {', '.join(names)} 的数据...")

        try:
            from app.services.llm_service import get_llm

            llm = get_llm(state.get("model_name", "gpt-4o"))
            from app.agents.collector_agent import CollectorAgent

            collector = CollectorAgent(llm=llm)
            result = await collector.collect(
                competitors=state["competitors"],
                focus=state.get("focus", "全方位分析"),
            )

            collected = result.get("collected_data", {})
            errors = result.get("errors", {})

            # 采集全部失败：未耗尽重试则回环重试，否则标记失败
            if not collected and errors:
                if retries < MAX_RETRIES:
                    logger.warning(
                        "[collect] All collection failed, retry %d/%d",
                        retries + 1,
                        MAX_RETRIES,
                    )
                    await asyncio.sleep(2.0 * (retries + 1))  # 退避后由路由回环重试
                    return {
                        "_collect_retries": retries + 1,
                        "collection_errors": errors,
                        "status": "running",
                        "progress": STAGE_PROGRESS_MAP["collect"],
                        "current_stage": "collect",
                    }
                return {
                    "collection_errors": errors,
                    "error_message": f"采集全部失败（重试 {MAX_RETRIES} 次后）: {errors}",
                    "status": "failed",
                }

            await self._report_progress(
                STAGE_PROGRESS_MAP["collect_done"],
                f"采集完成（{len(collected)} 个成功，{len(errors)} 个失败），开始深度分析...",
            )
            return {
                "collected_data": collected,
                "collection_errors": errors,
                "data_sources": result.get("data_sources", []),
                "data_quality": result.get("data_quality", {}),
                "progress": STAGE_PROGRESS_MAP["collect_done"],
                "current_stage": "analyze",
            }

        except Exception as exc:
            logger.error("[collect] Failed: %s", exc)
            if retries < MAX_RETRIES:
                await asyncio.sleep(1.0 * (retries + 1))  # 指数退避
                return {
                    "_collect_retries": retries + 1,
                    "status": "running",
                    "current_stage": "collect",
                }
            return {
                "error_message": f"采集失败（重试 {MAX_RETRIES} 次后）: {exc}",
                "status": "failed",
            }

    async def _analyze_node(self, state: OrchestratorState) -> dict[str, Any]:
        """深度分析节点（含重试逻辑）。

        调用 AnalyzerAgent 执行 6 维度分析。
        """
        logger.info("[analyze] Starting analysis for task %s", state.get("task_id"))
        retries = state.get("_analyze_retries", 0)
        collected = state.get("collected_data", {})

        if not collected:
            logger.warning("[analyze] No collected data, skipping")
            return {
                "error_message": "无采集数据，无法执行分析",
                "status": "failed",
            }

        await self._report_progress(55.0, "正在进行 6 维度深度分析（功能/定价/口碑/SWOT/机会/建议）...")

        try:
            from app.services.llm_service import get_llm

            llm = get_llm(state.get("model_name", "gpt-4o"))
            from app.agents.analyzer_agent import AnalyzerAgent

            analyzer = AnalyzerAgent(llm=llm)
            result: AnalysisResult = await analyzer.analyze(
                collected_data=collected,
                focus=state.get("focus", "全方位分析"),
                thread_id=state.get("task_id"),
            )

            await self._report_progress(STAGE_PROGRESS_MAP["analyze_done"], "分析完成，正在生成报告...")
            return {
                "analysis_result": result.model_dump(),
                "progress": STAGE_PROGRESS_MAP["analyze_done"],
                "current_stage": "report",
            }

        except Exception as exc:
            logger.error("[analyze] Failed: %s", exc)
            if retries < MAX_RETRIES:
                await asyncio.sleep(1.5 * (retries + 1))
                return {
                    "_analyze_retries": retries + 1,
                    "status": "running",
                    "current_stage": "analyze",
                }
            return {
                "error_message": f"分析失败（重试 {MAX_RETRIES} 次后）: {exc}",
                "status": "failed",
            }

    async def _report_node(self, state: OrchestratorState) -> dict[str, Any]:
        """报告生成节点（含重试逻辑）。

        调用 ReportAgent 生成 Markdown 报告。
        """
        logger.info("[report] Generating report for task %s", state.get("task_id"))
        retries = state.get("_report_retries", 0)

        analysis_dict = state.get("analysis_result")
        if not analysis_dict:
            return {
                "error_message": "无分析结果，无法生成报告",
                "status": "failed",
            }

        await self._report_progress(90.0, "正在生成 Markdown 报告...")

        try:
            from app.services.llm_service import get_llm

            llm = get_llm(state.get("model_name", "gpt-4o"))
            from app.agents.report_agent import ReportAgent

            report_agent = ReportAgent(llm=llm)
            analysis_result = AnalysisResult(**analysis_dict)

            competitors_names = [c["name"] for c in state.get("competitors", [])]
            title = f"{' vs '.join(competitors_names[:3])} 竞品分析报告" if competitors_names else "竞品分析报告"

            # 从采集数据中提取产品图片
            product_images: dict[str, list[str]] = {}
            for comp_name, comp_data in state.get("collected_data", {}).items():
                imgs = comp_data.get("product_images", []) if isinstance(comp_data, dict) else []
                if imgs:
                    product_images[comp_name] = imgs

            markdown = await report_agent.generate(
                analysis_result=analysis_result,
                title=title,
                focus=state.get("focus", "全方位分析"),
                product_images=product_images or None,
                data_quality=state.get("data_quality") or None,
            )

            # 本地化图片：下载远程截图到本地，避免 Firecrawl 签名 URL 过期失效
            from app.services.image_service import localize_report_images

            report_id = str(uuid4())
            markdown = await localize_report_images(markdown, report_id)

            # 持久化报告到数据库
            report_id = await self._save_report(
                task_id=state.get("task_id", ""),
                title=title,
                content=markdown,
                structured_data=analysis_dict,
                report_id=report_id,
            )

            return {
                "report_content": markdown,
                "report_id": report_id,
                "progress": STAGE_PROGRESS_MAP["report_done"],
                "current_stage": "done",
                "status": "completed",
            }

        except Exception as exc:
            logger.error("[report] Failed: %s", exc)
            if retries < MAX_RETRIES:
                await asyncio.sleep(1.0 * (retries + 1))
                return {
                    "_report_retries": retries + 1,
                    "status": "running",
                    "current_stage": "report",
                }
            return {
                "error_message": f"报告生成失败（重试 {MAX_RETRIES} 次后）: {exc}",
                "status": "failed",
            }

    async def _error_node(self, state: OrchestratorState) -> dict[str, Any]:
        """错误处理节点 — 记录最终失败状态。"""
        logger.error("[error_node] Task %s terminated with error: %s",
                     state.get("task_id"), state.get("error_message"))
        return {
            "status": "failed",
            "progress": 0.0,
            "current_stage": "done",
        }

    # -----------------------------------------------------------------------
    # 条件路由
    # -----------------------------------------------------------------------

    @staticmethod
    def _after_collect(
        state: OrchestratorState,
    ) -> Literal["collect", "analyze", "handle_error"]:
        """采集后的路由决策。

        有任意竞品采集成功 → 继续分析；
        节点标记失败（重试耗尽）→ 错误退出；
        其余情况（重试中）→ 回环重新采集。
        """
        if state.get("collected_data"):
            return "analyze"
        if state.get("status") == "failed":
            return "handle_error"
        return "collect"

    @staticmethod
    def _after_analyze(
        state: OrchestratorState,
    ) -> Literal["analyze", "generate_report", "handle_error"]:
        """分析后的路由决策。"""
        if state.get("analysis_result"):
            return "generate_report"
        if state.get("status") == "failed":
            return "handle_error"
        return "analyze"

    @staticmethod
    def _after_report(
        state: OrchestratorState,
    ) -> Literal["generate_report", "done", "handle_error"]:
        """报告生成后的路由决策。"""
        if state.get("status") == "completed":
            return "done"
        if state.get("status") == "failed":
            return "handle_error"
        return "generate_report"

    # -----------------------------------------------------------------------
    # 持久化
    # -----------------------------------------------------------------------

    @staticmethod
    async def _save_report(
        task_id: str,
        title: str,
        content: str,
        structured_data: dict[str, Any],
        report_id: str | None = None,
    ) -> str:
        """保存报告到 PostgreSQL。

        Args:
            task_id: 关联的分析任务 ID。
            title: 报告标题。
            content: Markdown 报告内容。
            structured_data: 结构化分析数据。
            report_id: 可选，外部传入的报告 ID（图片本地化需要提前确定）。

        Returns:
            str: 保存后的报告 ID。
        """
        try:
            from uuid import UUID

            from app.database import async_session_factory
            from app.models.report import Report
            from sqlalchemy.exc import IntegrityError

            report_id = report_id or str(uuid4())
            async with async_session_factory() as session:
                report = Report(
                    id=UUID(report_id),
                    task_id=UUID(task_id) if task_id else None,
                    title=title,
                    content=content,
                    structured_data=structured_data,
                )
                session.add(report)
                await session.commit()
            logger.info("Report saved: %s", report_id)
            return report_id
        except IntegrityError:
            # 如果 task_id 对应的 analysis_task 不存在，先创建任务记录再重试
            logger.warning("Task %s not found, creating task record for report", task_id)
            try:
                from app.models.analysis_task import AnalysisTask, TaskStatus

                async with async_session_factory() as session:
                    # 创建缺失的 task 记录
                    task = AnalysisTask(
                        id=UUID(task_id),
                        status=TaskStatus.COMPLETED,
                        focus="",
                        model_name="",
                        progress=100.0,
                    )
                    session.add(task)
                    await session.flush()  # 先 flush 获取 ID

                    # 重试保存报告
                    report = Report(
                        id=UUID(report_id),
                        task_id=UUID(task_id),
                        title=title,
                        content=content,
                        structured_data=structured_data,
                    )
                    session.add(report)
                    await session.commit()
                logger.info("Report saved with task: %s", report_id)
                return report_id
            except Exception as exc2:
                logger.error("Failed to save report (retry): %s", exc2)
                return ""
        except Exception as exc:
            logger.error("Failed to save report: %s", exc)
            return ""

    # -----------------------------------------------------------------------
    # 公开接口
    # -----------------------------------------------------------------------

    async def run(
        self,
        competitors: list[dict[str, str]],
        focus: str = "全方位分析",
        model_name: str = "gpt-4o",
        task_id: str | None = None,
        progress_callback: Any = None,
    ) -> dict[str, Any]:
        """执行完整的分析流程（非流式）。

        Args:
            competitors: 竞品列表 [{"name": "...", "url": "..."}]。
            focus: 分析重点。
            model_name: LLM 模型名称。
            task_id: 可选，外部传入的任务 ID（如 API 创建的 task）。不传则自动生成。
            progress_callback: 可选，async 回调 (progress: float, message: str) -> None。

        Returns:
            dict: 最终状态（含 analysis_result、report_content 等）。
        """
        self._progress_callback = progress_callback
        if task_id is None:
            task_id = str(uuid4())
        initial_state: OrchestratorState = {
            "task_id": task_id,
            "competitors": competitors,
            "focus": focus,
            "model_name": model_name,
            "status": "running",
            "progress": 0.0,
            "current_stage": "init",
            "collected_data": {},
            "collection_errors": {},
            "data_sources": [],
            "data_quality": {},
            "analysis_result": None,
            "report_content": None,
            "report_id": None,
            "error_message": None,
            "_collect_retries": 0,
            "_analyze_retries": 0,
            "_report_retries": 0,
        }

        final_state = await self._graph.ainvoke(
            initial_state,
            config={"configurable": {"thread_id": task_id}},
        )

        # 更新任务状态
        await self._update_task_status(task_id, final_state)

        return final_state

    async def stream(
        self,
        competitors: list[dict[str, str]],
        focus: str = "全方位分析",
        model_name: str = "gpt-4o",
        task_id: str | None = None,
    ):
        """执行完整的分析流程（流式，实时返回进度）。

        Args:
            competitors: 竞品列表。
            focus: 分析重点。
            model_name: LLM 模型名称。
            task_id: 可选，外部传入的任务 ID。

        Yields:
            dict: 每个节点的状态变更事件。
        """
        if task_id is None:
            task_id = str(uuid4())
        initial_state: OrchestratorState = {
            "task_id": task_id,
            "competitors": competitors,
            "focus": focus,
            "model_name": model_name,
            "status": "running",
            "progress": 0.0,
            "current_stage": "init",
            "collected_data": {},
            "collection_errors": {},
            "data_sources": [],
            "data_quality": {},
            "analysis_result": None,
            "report_content": None,
            "report_id": None,
            "error_message": None,
            "_collect_retries": 0,
            "_analyze_retries": 0,
            "_report_retries": 0,
        }

        async for event in self._graph.astream(
            initial_state,
            config={"configurable": {"thread_id": task_id}},
            stream_mode="values",
        ):
            yield event

    @staticmethod
    async def _update_task_status(
        task_id: str,
        final_state: dict[str, Any],
    ) -> None:
        """更新 PostgreSQL 中的任务状态。

        Args:
            task_id: 任务 UUID。
            final_state: 图执行完成后的最终状态。
        """
        try:
            from uuid import UUID

            from app.database import async_session_factory
            from app.models.analysis_task import AnalysisTask, TaskStatus

            async with async_session_factory() as session:
                # 查找并更新
                from sqlalchemy import select

                stmt = select(AnalysisTask).where(AnalysisTask.id == UUID(task_id))
                result = await session.execute(stmt)
                task = result.scalar_one_or_none()

                if task:
                    status_str = final_state.get("status", "failed")
                    task.status = TaskStatus(status_str) if status_str in ("pending", "running", "completed", "failed") else TaskStatus.FAILED
                    task.progress = final_state.get("progress", 0.0)
                    task.error_message = final_state.get("error_message")
                    await session.commit()
                    logger.info("Task %s status updated: %s", task_id, status_str)

        except Exception as exc:
            logger.warning("Failed to update task status: %s", exc)
