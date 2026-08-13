"""API 路由汇总 — 将各版本路由挂载到总路由器。"""

from fastapi import APIRouter

from app.api.v1.analyze import router as analyze_router
from app.api.v1.monitor import router as monitor_router
from app.api.v1.reports import router as reports_router

api_router = APIRouter(prefix="/api/v1")

api_router.include_router(analyze_router, tags=["分析任务"])
api_router.include_router(monitor_router, tags=["定时监控"])
api_router.include_router(reports_router, tags=["报告管理"])
