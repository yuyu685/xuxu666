"""监控变化行动建议生成单元测试。"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestGenerateChangeAdvice:
    @pytest.mark.asyncio
    async def test_generates_advice_on_success(self):
        """LLM 成功时返回建议文本。"""
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content="应监控该竞品定价动向，评估是否跟进。"))

        with patch("app.services.llm_service.get_llm", return_value=mock_llm):
            from app.services.change_advice import generate_change_advice

            changes = [{"type": "price_change", "competitor": "Notion", "detail": "Plus 涨 20%"}]
            advice = await generate_change_advice(changes, "定价对比")

        assert "定价" in advice
        mock_llm.ainvoke.assert_called_once()

    @pytest.mark.asyncio
    async def test_empty_changes_returns_empty(self):
        """无变化时不调用 LLM，返回空串。"""
        from app.services.change_advice import generate_change_advice

        with patch("app.services.llm_service.get_llm") as mock_llm:
            advice = await generate_change_advice([])
        assert advice == ""
        mock_llm.assert_not_called()

    @pytest.mark.asyncio
    async def test_llm_failure_returns_empty(self):
        """LLM 失败时返回空串，不抛异常（不阻断通知）。"""
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(side_effect=RuntimeError("connection error"))

        with patch("app.services.llm_service.get_llm", return_value=mock_llm):
            from app.services.change_advice import generate_change_advice

            changes = [{"type": "funding_event", "competitor": "A", "detail": "融资 1 亿"}]
            advice = await generate_change_advice(changes)

        assert advice == ""



def _make_async_sender(sent):
    async def _send(webhook, content):
        sent.append(content)
    return _send

class TestSendNotificationsAdvice:
    @pytest.mark.asyncio
    async def test_advice_appended_to_message(self, monkeypatch):
        """通知消息包含行动建议。"""
        from app.services.scheduler_service import MonitorConfig, SchedulerService

        sent: list[str] = []
        monkeypatch.setattr("app.config.settings.feishu_webhook_url", "https://feishu.test/hook")
        monkeypatch.setattr(
            SchedulerService,
            "_send_feishu",
            staticmethod(_make_async_sender(sent)),
        )

        config = MonitorConfig(
            competitors=[{"name": "Notion", "url": "https://notion.so"}],
            schedule_cron="0 9 * * 1",
            notify_channels=["feishu"],
        )
        changes = [{"type": "price_change", "competitor": "Notion", "detail": "涨 20%", "severity": "high"}]
        await SchedulerService._send_notifications(
            config=config, changes=changes, job_id="job-1", advice="建议：关注定价策略。"
        )

        assert sent, "应发送了飞书消息"
        assert "行动建议" in sent[0]
        assert "建议：关注定价策略。" in sent[0]
