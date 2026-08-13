"""编排器重试路由与调度器变化检测的单元测试。

均为纯逻辑测试，不依赖数据库和外部服务。
"""

from __future__ import annotations

from app.agents.orchestrator import CompetitorAnalysisOrchestrator
from app.services.scheduler_service import SchedulerService


class TestCollectRouting:
    """采集节点后的条件路由。"""

    def test_success_goes_to_analyze(self):
        """有采集数据 → 进入分析。"""
        state = {"collected_data": {"Notion": {"x": 1}}, "status": "running"}
        assert CompetitorAnalysisOrchestrator._after_collect(state) == "analyze"

    def test_retry_loops_back_to_collect(self):
        """无数据且未标记失败（重试中）→ 回环重新采集。"""
        state = {"collected_data": {}, "_collect_retries": 1, "status": "running"}
        assert CompetitorAnalysisOrchestrator._after_collect(state) == "collect"

    def test_failed_goes_to_error(self):
        """重试耗尽标记失败 → 错误分支。"""
        state = {"collected_data": {}, "status": "failed",
                 "error_message": "采集全部失败"}
        assert CompetitorAnalysisOrchestrator._after_collect(state) == "handle_error"

    def test_partial_success_still_analyzes(self):
        """部分竞品失败但有任一成功 → 继续分析。"""
        state = {
            "collected_data": {"Notion": {"x": 1}},
            "collection_errors": {"Airtable": "timeout"},
            "status": "running",
        }
        assert CompetitorAnalysisOrchestrator._after_collect(state) == "analyze"


class TestAnalyzeRouting:
    """分析节点后的条件路由。"""

    def test_result_goes_to_report(self):
        state = {"analysis_result": {"overview": "..."}, "status": "running"}
        assert CompetitorAnalysisOrchestrator._after_analyze(state) == "generate_report"

    def test_retry_loops_back_to_analyze(self):
        state = {"analysis_result": None, "_analyze_retries": 2, "status": "running"}
        assert CompetitorAnalysisOrchestrator._after_analyze(state) == "analyze"

    def test_failed_goes_to_error(self):
        state = {"analysis_result": None, "status": "failed"}
        assert CompetitorAnalysisOrchestrator._after_analyze(state) == "handle_error"


class TestReportRouting:
    """报告节点后的条件路由。"""

    def test_completed_ends(self):
        state = {"status": "completed"}
        assert CompetitorAnalysisOrchestrator._after_report(state) == "done"

    def test_retry_loops_back_to_report(self):
        state = {"status": "running", "_report_retries": 1}
        assert CompetitorAnalysisOrchestrator._after_report(state) == "generate_report"

    def test_failed_goes_to_error(self):
        state = {"status": "failed"}
        assert CompetitorAnalysisOrchestrator._after_report(state) == "handle_error"


class TestChangeDetection:
    """监控变化检测规则。"""

    def test_price_change_above_threshold(self):
        """价格变动 >15% 触发告警。"""
        curr = {"Notion": {"pricing": [{"plan": "Plus", "price": "$15"}]}}
        prev = {"Notion": {"pricing": [{"plan": "Plus", "price": "$10"}]}}
        changes = SchedulerService._detect_changes(curr, prev)
        price_changes = [c for c in changes if c["type"] == "price_change"]
        assert len(price_changes) == 1
        assert "上涨" in price_changes[0]["detail"]

    def test_price_change_below_threshold_ignored(self):
        """价格变动 <15% 不告警。"""
        curr = {"Notion": {"pricing": [{"plan": "Plus", "price": "$11"}]}}
        prev = {"Notion": {"pricing": [{"plan": "Plus", "price": "$10"}]}}
        changes = SchedulerService._detect_changes(curr, prev)
        assert not [c for c in changes if c["type"] == "price_change"]

    def test_new_feature_detected(self):
        """新功能出现在告警中。"""
        curr = {"Notion": {"products": [{"key_features": ["Docs", "AI 助手"]}]}}
        prev = {"Notion": {"products": [{"key_features": ["Docs"]}]}}
        changes = SchedulerService._detect_changes(curr, prev)
        assert any(c["type"] == "new_feature" for c in changes)

    def test_funding_event_detected(self):
        """新闻标题含融资关键词触发高严重度告警。"""
        curr = {"Notion": {"latest_news": [{"title": "Notion 完成 C 轮融资"}]}}
        prev = {"Notion": {"latest_news": []}}
        changes = SchedulerService._detect_changes(curr, prev)
        funding = [c for c in changes if c["type"] == "funding_event"]
        assert len(funding) == 1
        assert funding[0]["severity"] == "high"

    def test_first_run_without_previous_baseline(self):
        """无历史快照（首轮）不误报差异类告警。"""
        curr = {"Notion": {"pricing": [{"plan": "Plus", "price": "$10"}],
                           "products": [{"key_features": ["Docs"]}]}}
        changes = SchedulerService._detect_changes(curr, {})
        # 价格和新功能都需要历史基线，首轮应为空
        assert changes == []

    def test_first_run_funding_news_not_reported(self):
        """首轮新闻即便含融资关键词也不误报（基线建立前不是变化）。"""
        curr = {"Notion": {"latest_news": [{"title": "Notion 完成 C 轮融资"}]}}
        changes = SchedulerService._detect_changes(curr, {})
        assert changes == []

    def test_funding_news_same_as_baseline_not_reported(self):
        """与历史基线相同的融资新闻不重复告警。"""
        curr = {"Notion": {"latest_news": [{"title": "Notion 完成 C 轮融资"}]}}
        prev = {"Notion": {"latest_news": [{"title": "Notion 完成 C 轮融资"}]}}
        changes = SchedulerService._detect_changes(curr, prev)
        assert not [c for c in changes if c["type"] == "funding_event"]
