"""API 接口单元测试。

覆盖: 健康检查、分析触发、进度查询、监控 CRUD、报告列表。
依赖 conftest.py 的 async_client fixture。
"""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest


class TestHealthCheck:
    """健康检查端点。"""

    @pytest.mark.asyncio
    async def test_health_returns_ok(self, async_client):
        """GET /health 返回 200，含 status 和 checks。"""
        with patch("app.main.check_db_connection", new_callable=AsyncMock, return_value=True):
            response = await async_client.get("/health")

        assert response.status_code == 200
        data = response.json()
        assert "status" in data
        assert "version" in data
        assert "checks" in data
        assert "database" in data["checks"]


class TestAnalyzeEndpoint:
    """POST /api/v1/analyze 和 GET /api/v1/analyze/{id}。"""

    @pytest.mark.asyncio
    async def test_trigger_analysis_returns_201(self, async_client, db_override, sample_analyze_request):
        """触发分析返回 201 和 task_id。"""
        # mock 掉后台执行函数，避免 BackgroundTasks 触碰真实数据库
        with patch("app.api.v1.analyze._execute_analysis", new_callable=AsyncMock):
            response = await async_client.post(
                "/api/v1/analyze",
                json=sample_analyze_request,
            )

        assert response.status_code == 201
        data = response.json()
        assert "task_id" in data
        assert data["status"] == "pending"
        db_override.add.assert_called_once()

    @pytest.mark.asyncio
    async def test_trigger_analysis_validates_input(self, async_client):
        """无效请求返回 422（Pydantic 校验）。"""
        # 缺少必填字段 competitors
        response = await async_client.post("/api/v1/analyze", json={"focus": "test"})
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_trigger_analysis_max_competitors(self, async_client):
        """超过 5 个竞品返回 422。"""
        competitors = [{"name": f"Comp{i}", "url": f"https://comp{i}.com"} for i in range(6)]
        response = await async_client.post(
            "/api/v1/analyze",
            json={"competitors": competitors, "model": "gpt-4o"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_trigger_analysis_invalid_model(self, async_client, sample_competitors):
        """不支持的模型返回 422。"""
        response = await async_client.post(
            "/api/v1/analyze",
            json={"competitors": sample_competitors, "model": "gpt-3.5-turbo"},
        )
        assert response.status_code == 422

    @pytest.mark.asyncio
    async def test_get_nonexistent_task(self, async_client, db_override):
        """查询不存在的任务返回 404。"""
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None
        db_override.execute.return_value = result_mock

        response = await async_client.get(
            "/api/v1/analyze/00000000-0000-0000-0000-000000000000"
        )
        assert response.status_code == 404


class TestTasksEndpoint:
    """GET /api/v1/analyze/tasks 任务列表。"""

    def _make_task(self, status="failed", error=None):
        from app.models.analysis_task import AnalysisTask, TaskStatus
        import uuid

        return AnalysisTask(
            id=uuid.uuid4(),
            status=TaskStatus(status),
            focus="测试",
            model_name="deepseek-v4-flash",
            competitors=[{"name": "Notion"}],
            progress=50.0,
            error_message=error,
        )

    @pytest.mark.asyncio
    async def test_list_tasks(self, async_client, db_override):
        """列出任务，返回状态与错误信息。"""
        task = self._make_task(status="failed", error="采集超时")
        result_mock = MagicMock()
        result_mock.scalars.return_value.all.return_value = [task]
        db_override.execute.return_value = result_mock

        response = await async_client.get("/api/v1/analyze/tasks?status=failed")
        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1
        item = data["items"][0]
        assert item["status"] == "failed"
        assert item["error_message"] == "采集超时"
        assert item["competitors"] == ["Notion"]

    @pytest.mark.asyncio
    async def test_list_tasks_invalid_status(self, async_client):
        """非法状态返回 400。"""
        response = await async_client.get("/api/v1/analyze/tasks?status=weird")
        assert response.status_code == 400


class TestMonitorEndpoint:
    """POST/GET/DELETE /api/v1/monitor。"""

    @pytest.mark.asyncio
    async def test_create_monitor_valid(self, async_client, sample_monitor_request):
        """创建监控任务返回 201。"""
        with patch("app.api.v1.monitor.get_scheduler") as mock_sched:
            mock_sched.return_value.add_monitor = AsyncMock(return_value="job-123")
            response = await async_client.post(
                "/api/v1/monitor",
                json=sample_monitor_request,
            )

        assert response.status_code == 201
        data = response.json()
        assert data["job_id"] == "job-123"

    @pytest.mark.asyncio
    async def test_create_monitor_invalid_cron(self, async_client):
        """无效 Cron 表达式可从 Python 层面捕获（APScheduler 会在 add_job 时抛异常）。"""
        with patch("app.api.v1.monitor.get_scheduler") as mock_sched:
            mock_sched.return_value.add_monitor = AsyncMock(side_effect=ValueError("Invalid cron"))
            response = await async_client.post(
                "/api/v1/monitor",
                json={
                    "competitors": [{"name": "Test", "url": "https://test.com"}],
                    "schedule_cron": "not-a-cron",
                },
            )

        assert response.status_code == 400

    @pytest.mark.asyncio
    async def test_list_monitors(self, async_client):
        """列出监控返回列表。"""
        with patch("app.api.v1.monitor.get_scheduler") as mock_sched:
            mock_sched.return_value.list_monitors = AsyncMock(return_value=[
                {"id": "job-1", "name": "test", "next_run": "2024-01-01", "trigger": "cron"},
            ])
            response = await async_client.get("/api/v1/monitor")

        assert response.status_code == 200
        data = response.json()
        assert data["count"] == 1

    @pytest.mark.asyncio
    async def test_delete_monitor(self, async_client):
        """删除监控返回成功。"""
        with patch("app.api.v1.monitor.get_scheduler") as mock_sched:
            mock_sched.return_value.remove_monitor = AsyncMock(return_value=True)
            response = await async_client.delete("/api/v1/monitor/job-123")

        assert response.status_code == 200
        assert response.json()["deleted"] is True

    @pytest.mark.asyncio
    async def test_delete_nonexistent_monitor(self, async_client):
        """删除不存在的监控返回 404。"""
        with patch("app.api.v1.monitor.get_scheduler") as mock_sched:
            mock_sched.return_value.remove_monitor = AsyncMock(return_value=False)
            response = await async_client.delete("/api/v1/monitor/nonexistent")

        assert response.status_code == 404


class TestReportsEndpoint:
    """GET /api/v1/reports。"""

    @pytest.mark.asyncio
    async def test_list_reports_empty(self, async_client, db_override):
        """空报告列表返回 200。"""
        count_result = MagicMock()
        count_result.scalar.return_value = 0
        list_result = MagicMock()
        list_result.scalars.return_value.all.return_value = []
        db_override.execute.side_effect = [count_result, list_result]

        response = await async_client.get("/api/v1/reports?page=1&page_size=10")

        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 0
        assert data["items"] == []

    @pytest.mark.asyncio
    async def test_get_nonexistent_report(self, async_client, db_override):
        """查询不存在的报告返回 404。"""
        result_mock = MagicMock()
        result_mock.scalar_one_or_none.return_value = None
        db_override.execute.return_value = result_mock

        response = await async_client.get(
            "/api/v1/reports/00000000-0000-0000-0000-000000000000"
        )
        assert response.status_code == 404

    @pytest.mark.asyncio
    async def test_list_reports_validates_pagination(self, async_client):
        """负数页码返回 422。"""
        response = await async_client.get("/api/v1/reports?page=0")
        assert response.status_code == 422
