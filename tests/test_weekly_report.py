"""周期竞品周报（R5.1）与通知重试（R5.3）单元测试。"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestNotificationRetry:
    @pytest.mark.asyncio
    async def test_retries_then_succeeds(self):
        """首次失败，重试后成功。"""
        from app.services.scheduler_service import SchedulerService

        fake_resp = MagicMock()
        fake_resp.status_code = 500

        fake_ok_resp = MagicMock()
        fake_ok_resp.status_code = 200

        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.post = AsyncMock(side_effect=[fake_resp, fake_ok_resp])

        with patch("httpx.AsyncClient", return_value=fake_client):
            ok = await SchedulerService._post_with_retry(
                "https://test/hook", {"x": 1}, name="Test", retries=3
            )

        assert ok is True
        assert fake_client.post.await_count == 2  # 失败1次 + 成功1次

    @pytest.mark.asyncio
    async def test_exhausts_retries_returns_false(self):
        """连续失败耗尽重试，返回 False。"""
        from app.services.scheduler_service import SchedulerService

        fake_client = MagicMock()
        fake_client.__aenter__ = AsyncMock(return_value=fake_client)
        fake_client.__aexit__ = AsyncMock(return_value=False)
        fake_client.post = AsyncMock(side_effect=Exception("network error"))

        with patch("httpx.AsyncClient", return_value=fake_client):
            ok = await SchedulerService._post_with_retry(
                "https://test/hook", {"x": 1}, name="Test", retries=3
            )

        assert ok is False
        assert fake_client.post.await_count == 3


class TestWeeklySummary:
    @pytest.mark.asyncio
    async def test_empty_activity_returns_empty(self):
        """无活动时返回空串。"""
        from app.services.weekly_report import generate_weekly_summary

        with patch("app.services.weekly_report._collect_week_activity", new_callable=AsyncMock, return_value={"alert_count": 0, "report_count": 0}):
            summary = await generate_weekly_summary()
        assert summary == ""

    @pytest.mark.asyncio
    async def test_generates_summary_with_activity(self):
        """有活动时生成周报摘要。"""
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(return_value=MagicMock(content="本周竞品动态要点..."))

        activity = {"alert_count": 2, "report_count": 1, "alerts": [], "new_reports": []}
        with (
            patch("app.services.weekly_report._collect_week_activity", new_callable=AsyncMock, return_value=activity),
            patch("app.services.llm_service.get_llm", return_value=mock_llm),
        ):
            from app.services.weekly_report import generate_weekly_summary

            summary = await generate_weekly_summary()

        assert "本周竞品动态要点" in summary

    @pytest.mark.asyncio
    async def test_llm_failure_returns_empty(self):
        """LLM 失败时返回空串，不抛异常。"""
        mock_llm = MagicMock()
        mock_llm.ainvoke = AsyncMock(side_effect=RuntimeError("llm error"))

        activity = {"alert_count": 1, "report_count": 0, "alerts": [], "new_reports": []}
        with (
            patch("app.services.weekly_report._collect_week_activity", new_callable=AsyncMock, return_value=activity),
            patch("app.services.llm_service.get_llm", return_value=mock_llm),
        ):
            from app.services.weekly_report import generate_weekly_summary

            summary = await generate_weekly_summary()

        assert summary == ""
