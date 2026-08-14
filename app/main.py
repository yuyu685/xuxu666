"""FastAPI 应用入口 — CompetitorRadar 智能竞品分析助手。

启动: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import settings
from app.database import check_db_connection

# ---------------------------------------------------------------------------
# 日志配置
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=getattr(logging, settings.app_log_level, logging.INFO),
    format="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# 生命周期
# ---------------------------------------------------------------------------


@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI 应用生命周期管理。

    启动:
    - 验证数据库连接
    - 初始化 Qdrant collection
    - 启动定时调度器

    关闭:
    - 关闭调度器
    - 清理连接
    """
    # === 启动 ===
    logger.info("CompetitorRadar %s starting (env=%s)", settings.app_version, settings.app_env)

    # 数据库连接检查
    db_ok = await check_db_connection()
    if not db_ok:
        logger.warning("Database connection failed — check PostgreSQL settings")

    # 清理僵尸任务：进程重启后，running/pending 的任务后台线程已死，不可能再完成
    try:
        from sqlalchemy import update

        from app.database import async_session_factory
        from app.models.analysis_task import AnalysisTask, TaskStatus

        async with async_session_factory() as session:
            result = await session.execute(
                update(AnalysisTask)
                .where(AnalysisTask.status.in_([TaskStatus.RUNNING, TaskStatus.PENDING]))
                .values(status=TaskStatus.FAILED, error_message="服务重启，分析任务中断")
            )
            await session.commit()
            if result.rowcount:
                logger.info("Marked %d stale tasks as failed", result.rowcount)
    except Exception as exc:
        logger.warning("Failed to clean stale tasks (non-fatal): %s", exc)

    # 初始化 Qdrant collection
    try:
        from app.services.vector_store_service import VectorStoreService
        vs = VectorStoreService()
        await vs.ensure_collection()
        info = await vs.collection_info()
        logger.info("Qdrant collection ready: %s", info)
    except Exception as exc:
        logger.warning("Qdrant init failed (non-fatal): %s", exc)

    # 启动定时调度器，并从数据库恢复已持久化的监控任务
    try:
        from app.api.v1.monitor import get_scheduler
        scheduler = get_scheduler()  # 自动启动
        restored = await scheduler.load_persisted_monitors()
        logger.info("Scheduler started, %d persisted monitors restored", restored)
    except Exception as exc:
        logger.warning("Scheduler init failed (non-fatal): %s", exc)

    yield  # === 应用运行中 ===

    # === 关闭 ===
    try:
        from app.api.v1.monitor import _scheduler
        if _scheduler is not None:
            _scheduler.shutdown(wait=False)
            logger.info("Scheduler shutdown")
    except Exception:
        pass

    logger.info("CompetitorRadar shutdown complete")


# ---------------------------------------------------------------------------
# FastAPI 应用实例
# ---------------------------------------------------------------------------

app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="智能竞品分析助手 — 基于 LangChain + LangGraph + Firecrawl 的多维度竞品分析系统",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# 中间件
# ---------------------------------------------------------------------------

# CORS：allow_credentials 与通配符 "*" 互斥（浏览器会拒绝该组合），
# 通配符仅限本地开发；生产环境在 .env 配置具体域名白名单
_cors_origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()] or ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=_cors_origins != ["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


# ---------------------------------------------------------------------------
# API Key 鉴权中间件（纯 ASGI，无第三方依赖）
# ---------------------------------------------------------------------------
@app.middleware("http")
async def api_key_middleware(request, call_next):
    """API 鉴权：接受 X-API-Key 请求头或 cr_session 会话 Cookie。

    - settings.api_auth_key 为空时（开发环境），放行所有请求。
    - 设置后，/health 和 /docs 等公开路径免校验；
      其余路径需携带正确 Key（Header 或 Cookie 二选一）。
    - Web UI 由后端设置 HttpOnly 的 cr_session Cookie（页面不暴露 Key），
      同源请求自动携带，浏览器无需知道 Key。
    """
    from fastapi.responses import JSONResponse

    PUBLIC_PATHS = {"/", "/health", "/docs", "/redoc", "/openapi.json"}

    if request.url.path in PUBLIC_PATHS:
        return await call_next(request)

    if not settings.api_auth_key:
        # 未配置鉴权 key，放行
        return await call_next(request)

    api_key = request.headers.get("X-API-Key", "")
    session_key = request.cookies.get("cr_session", "")
    # 恒定时间比较，避免时序攻击逐字节猜解 Key
    import hmac

    key_ok = hmac.compare_digest(api_key, settings.api_auth_key)
    session_ok = hmac.compare_digest(session_key, settings.api_auth_key)
    if not key_ok and not session_ok:
        return JSONResponse(
            status_code=401,
            content={"detail": "无效的 API Key，请在 X-API-Key 请求头中提供正确的 Key"},
        )

    return await call_next(request)


# ---------------------------------------------------------------------------
# 路由
# ---------------------------------------------------------------------------

app.include_router(api_router)

# 用户界面（首页）
from app.ui import router as ui_router  # noqa: E402

app.include_router(ui_router)


# ---------------------------------------------------------------------------
# 健康检查
# ---------------------------------------------------------------------------

@app.get("/health", tags=["系统"])
async def health_check() -> dict:
    """健康检查端点。

    Returns:
        dict: {"status": "ok", "version": "...", "checks": {...}}
    """
    checks = {
        "database": await check_db_connection(),
        "qdrant": False,
        "scheduler": False,
    }

    # Qdrant
    try:
        from app.services.vector_store_service import VectorStoreService
        vs = VectorStoreService()
        info = await vs.collection_info()
        checks["qdrant"] = "error" not in info
    except Exception:
        checks["qdrant"] = False

    # Scheduler
    try:
        from app.api.v1.monitor import _scheduler
        checks["scheduler"] = _scheduler is not None
    except Exception:
        checks["scheduler"] = False

    all_ok = all(checks.values())

    return {
        "status": "ok" if all_ok else "degraded",
        "app": settings.app_name,
        "version": settings.app_version,
        "environment": settings.app_env,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# 启动入口（直接 python app/main.py 时可用）
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=settings.fastapi_port,
        reload=settings.app_debug,
        log_level=settings.app_log_level.lower(),
    )
