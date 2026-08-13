"""Celery 异步任务模块（按需扩展）。

当前分析任务由 orchestor 直接通过 FastAPI 接口触发（流式场景需要同步等待）。
Celery 任务适用于：
- 定时监控触发的分析
- 批量分析任务
- 不需要实时返回进度的场景
"""

from __future__ import annotations

from app.services.celery_app import app
