"""定时监控调度服务 — 基于 APScheduler 的竞品变化监控。

功能:
- 按 Cron 表达式定时执行竞品重采集
- 对比历史快照，检测关键变化
- 变化检测规则: 价格 >15%、新功能上线、重大负面舆情、融资/并购
- 变更摘要推送到飞书/钉钉 Webhook
- 监控任务配置与历史快照持久化到 PostgreSQL，容器重启后自动恢复
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from pydantic import BaseModel, Field

from app.config import settings

logger = logging.getLogger(__name__)

# 调度器统一时区：Cron 表达式按此解释。容器默认 UTC，若 CronTrigger 不显式指定时区，
# APScheduler 会用 UTC（调度器的 timezone 参数不会覆盖已带 UTC 时区的 trigger），导致 cron 错 8 小时。
SCHED_TIMEZONE = "Asia/Shanghai"


# =============================================================================
# 数据模型
# =============================================================================


class MonitorConfig(BaseModel):
    """单条监控任务配置。"""

    job_id: str = Field(default_factory=lambda: str(uuid4()))
    competitors: list[dict[str, str]]  # [{"name": "...", "url": "..."}]
    schedule_cron: str  # "0 9 * * 1"
    notify_channels: list[str] = Field(default_factory=list)  # ["feishu", "dingtalk"]
    focus: str = "变化监控"
    # 默认用配置的主模型（不要硬编码 gpt-* —— 部署环境未必配了 OpenAI key）
    model_name: str = Field(default_factory=lambda: settings.llm_primary_model)
    # R2.2 频率分层：high = 高价值竞品，建议更高频率
    priority: str = "normal"
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


# =============================================================================
# 变化检测阈值
# =============================================================================

PRICE_CHANGE_THRESHOLD = 0.15  # 15%
SENTIMENT_SHIFT_THRESHOLD = 0.20  # 负面比例变动 >20 个百分点


# =============================================================================
# 调度服务
# =============================================================================


class SchedulerService:
    """定时监控调度服务。

    封装 APScheduler 异步调度器，管理监控任务的生命周期。

    Usage:
        service = SchedulerService()
        service.start()
        service.add_monitor(MonitorConfig(competitors=[...], schedule_cron="0 9 * * 1"))
    """

    # 调度器分布式锁（多副本时保证只有一个实例运行调度器）
    _LOCK_KEY = "competitor_radar:scheduler_lock"
    _LOCK_TTL = 60  # 秒；后台线程每 TTL/2 续期一次
    # 监控任务变更广播（跨实例：任一实例增删监控后，持锁实例实时对齐调度器）
    _SYNC_CHANNEL = "competitor_radar:monitor_sync"

    def __init__(self) -> None:
        """初始化调度器。"""
        self._scheduler = AsyncIOScheduler(
            timezone=SCHED_TIMEZONE,
            job_defaults={
                "coalesce": True,        # 合并错过的执行
                "max_instances": 1,      # 同一任务最多 1 个实例并行
                "misfire_grace_time": 300,  # 错过 5 分钟内仍执行
            },
        )
        # 注意：历史快照不保存在内存中，统一以数据库 monitor_jobs.last_snapshot 为基线
        #（调度器与 worker 是不同进程，内存快照无法共享）
        self._lock_acquired = False
        self._instance_id = str(uuid4())
        self._lock_thread: threading.Thread | None = None
        self._listener_thread: threading.Thread | None = None
        self._loop: Any = None  # 运行中的事件循环（用于线程→异步桥接 reconcile）

    # -----------------------------------------------------------------------
    # 生命周期
    # -----------------------------------------------------------------------

    def start(self) -> None:
        """启动调度器（多副本时先抢 Redis 分布式锁，只有持锁实例真正运行）。"""
        if self._scheduler.running:
            return
        if not self._acquire_lock():
            logger.warning(
                "Scheduler 分布式锁未获取（另一实例持有），本实例跳过调度器启动；监控仍可通过 API 管理"
            )
            return
        try:
            self._loop = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None
        self._scheduler.start()
        self._lock_acquired = True
        self._start_lock_renewal()
        self._start_sync_listener()
        logger.info("Scheduler started (timezone=Asia/Shanghai, instance=%s)", self._instance_id[:8])

    def shutdown(self, wait: bool = True) -> None:
        """关闭调度器并释放分布式锁。

        Args:
            wait: 是否等待正在执行的任务完成。
        """
        if self._scheduler.running:
            self._scheduler.shutdown(wait=wait)
            logger.info("Scheduler shutdown")
        self._release_lock()
        self._lock_acquired = False

    # -----------------------------------------------------------------------
    # 跨实例监控同步（Redis pubsub）
    # -----------------------------------------------------------------------

    def _start_sync_listener(self) -> None:
        """持锁实例订阅监控变更广播，收到后从 DB 全量对齐调度器。

        断线时指数退避重连，避免跨实例同步永久失效。
        """
        if not settings.scheduler_lock_enabled or self._loop is None:
            return

        def _listen() -> None:
            backoff = 2.0
            while self._lock_acquired:
                client = None
                pubsub = None
                try:
                    client = self._redis_client()
                    pubsub = client.pubsub()
                    pubsub.subscribe(self._SYNC_CHANNEL)
                    backoff = 2.0  # 连接成功，重置退避
                    for msg in pubsub.listen():
                        if msg.get("type") != "message" or not self._lock_acquired:
                            continue
                        try:
                            future = asyncio.run_coroutine_threadsafe(
                                self._reconcile_monitors_from_db(), self._loop
                            )
                            future.result(timeout=30)
                        except Exception as exc:
                            logger.warning("Monitor sync reconcile failed: %s", exc)
                except Exception as exc:
                    logger.warning(
                        "Monitor sync listener disconnected: %s, reconnecting in %.0fs", exc, backoff
                    )
                    time.sleep(backoff)
                    backoff = min(backoff * 2, 60.0)  # 指数退避，上限 60s
                finally:
                    if pubsub is not None:
                        try:
                            pubsub.close()
                        except Exception:
                            pass
                    if client is not None:
                        try:
                            client.close()
                        except Exception:
                            pass

        self._listener_thread = threading.Thread(target=_listen, name="monitor-sync-listener", daemon=True)
        self._listener_thread.start()

    def _publish_monitor_sync(self) -> None:
        """广播监控变更事件（其他实例收到后触发 reconcile）。"""
        if not settings.scheduler_lock_enabled:
            return
        try:
            client = self._redis_client()
            try:
                client.publish(self._SYNC_CHANNEL, self._instance_id)
            finally:
                client.close()
        except Exception as exc:
            logger.warning("Failed to publish monitor sync: %s", exc)

    async def _reconcile_monitors_from_db(self) -> int:
        """全量对齐调度器与数据库的监控任务（新增/更新/删除）。

        Returns:
            int: 数据库中的活跃监控数。
        """
        from app.database import async_session_factory
        from app.models.monitor_job import MonitorJob
        from sqlalchemy import select

        try:
            async with async_session_factory() as session:
                result = await session.execute(select(MonitorJob))
                rows = result.scalars().all()
        except Exception as exc:
            logger.error("Failed to load monitors for reconcile: %s", exc)
            return 0

        db_ids: set[str] = set()
        for row in rows:
            db_ids.add(str(row.id))
            config = MonitorConfig(
                job_id=str(row.id),
                competitors=row.competitors or [],
                schedule_cron=row.schedule_cron,
                notify_channels=row.notify_channels or [],
                focus=row.focus or "变化监控",
                model_name=row.model_name or settings.llm_primary_model,
                priority=row.priority or "normal",
            )
            try:
                self._register_job(config)  # replace_existing=True 处理新增与更新
            except Exception as exc:
                logger.error("Failed to sync monitor %s: %s", row.id, exc)

        # 移除数据库中已删除的 job
        removed = 0
        for job in list(self._scheduler.get_jobs()):
            if job.id not in db_ids:
                try:
                    self._scheduler.remove_job(job.id)
                    removed += 1
                except Exception:
                    pass

        logger.info("Monitor reconciled: %d active, %d removed", len(db_ids), removed)
        return len(db_ids)

    # -----------------------------------------------------------------------
    # 分布式锁（Redis SET NX EX）
    # -----------------------------------------------------------------------

    def _redis_client(self) -> Any:
        """创建同步 Redis 客户端（锁操作为微秒级，同步即可）。"""
        import redis

        return redis.Redis(
            host=settings.redis_host,
            port=settings.redis_port,
            password=settings.redis_password or None,
            db=settings.redis_db,
            socket_connect_timeout=3,
            socket_timeout=3,
        )

    def _acquire_lock(self) -> bool:
        """尝试获取调度器锁。

        Redis 不可用时退化：返回 True（按单实例处理，不阻塞调度器）。
        """
        if not settings.scheduler_lock_enabled:
            return True
        try:
            client = self._redis_client()
            try:
                acquired = client.set(self._LOCK_KEY, self._instance_id, nx=True, ex=self._LOCK_TTL)
                return bool(acquired)
            finally:
                client.close()
        except Exception as exc:
            logger.warning("Scheduler lock acquire failed (%s); 按单实例运行", exc)
            return True

    def _release_lock(self) -> None:
        """释放锁（仅当锁的持有者是本实例，用 Lua 保证原子性）。"""
        if not self._lock_acquired:
            return
        self._lock_acquired = False
        if not settings.scheduler_lock_enabled:
            return
        try:
            client = self._redis_client()
            try:
                # 原子删除：仅当 value 匹配本实例 ID
                client.eval(
                    "if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
                    1,
                    self._LOCK_KEY,
                    self._instance_id,
                )
            finally:
                client.close()
        except Exception as exc:
            logger.warning("Scheduler lock release failed: %s", exc)

    def _start_lock_renewal(self) -> None:
        """后台线程定期续期锁，防止实例存活时锁过期被其他实例抢走。"""
        def _renew() -> None:
            while self._lock_acquired:
                try:
                    client = self._redis_client()
                    try:
                        # Lua 原子续期：仅当锁值仍属于本实例时才续期。
                        # 若进程假死导致锁被抢占，本实例的续期线程不能替新持有者续命（避免双主）。
                        client.eval(
                            "if redis.call('get', KEYS[1]) == ARGV[1] then "
                            "return redis.call('expire', KEYS[1], ARGV[2]) else return 0 end",
                            1,
                            self._LOCK_KEY,
                            self._instance_id,
                            self._LOCK_TTL,
                        )
                    finally:
                        client.close()
                except Exception as exc:
                    logger.warning("Scheduler lock renew failed: %s", exc)
                time.sleep(self._LOCK_TTL / 2)

        self._lock_thread = threading.Thread(target=_renew, name="scheduler-lock-renew", daemon=True)
        self._lock_thread.start()

    # -----------------------------------------------------------------------
    # 监控任务管理
    # -----------------------------------------------------------------------

    def _register_job(self, config: MonitorConfig) -> None:
        """把监控任务注册进内存调度器（不写数据库）。

        Args:
            config: 监控任务配置。

        Raises:
            ValueError: Cron 表达式无效。
        """
        trigger = CronTrigger.from_crontab(config.schedule_cron, timezone=SCHED_TIMEZONE)

        self._scheduler.add_job(
            func=self._execute_monitor,
            trigger=trigger,
            args=[config],
            id=config.job_id,
            name=f"monitor_{config.competitors[0]['name']}" if config.competitors else "monitor_unknown",
            replace_existing=True,
        )

    async def add_monitor(self, config: MonitorConfig) -> str:
        """添加一个定时监控任务（注册到调度器并持久化到数据库）。

        Args:
            config: 监控任务配置。

        Returns:
            str: 任务 ID (job_id)。

        Raises:
            ValueError: Cron 表达式无效（此时不会写数据库）。
        """
        # 先注册（校验 Cron），失败则不落库
        self._register_job(config)

        try:
            await self._persist_job(config)
        except Exception as exc:
            # 持久化失败时回滚调度器注册，避免出现"内存有任务、数据库没有"的不一致
            logger.error("Failed to persist monitor %s: %s", config.job_id, exc)
            try:
                self._scheduler.remove_job(config.job_id)
            except Exception:
                pass
            raise

        # 广播变更：跨实例时持锁实例实时对齐调度器
        self._publish_monitor_sync()

        logger.info(
            "Monitor added: id=%s, cron=%s, competitors=%s",
            config.job_id,
            config.schedule_cron,
            [c["name"] for c in config.competitors],
        )
        return config.job_id

    async def remove_monitor(self, job_id: str) -> bool:
        """移除监控任务（从调度器和数据库中同时删除）。

        Args:
            job_id: 任务 ID。

        Returns:
            bool: 是否成功移除（调度器或数据库中存在任一即视为移除成功）。
        """
        removed_from_scheduler = True
        try:
            self._scheduler.remove_job(job_id)
        except Exception:
            removed_from_scheduler = False

        removed_from_db = await self._delete_job(job_id)

        if removed_from_scheduler or removed_from_db:
            # 广播变更：跨实例时持锁实例实时对齐调度器
            self._publish_monitor_sync()
            logger.info("Monitor removed: %s (scheduler=%s, db=%s)",
                        job_id, removed_from_scheduler, removed_from_db)
            return True
        logger.error("Failed to remove monitor %s: not found", job_id)
        return False

    async def load_persisted_monitors(self) -> int:
        """应用启动时从数据库恢复所有监控任务（复用 reconcile 全量对齐）。"""
        return await self._reconcile_monitors_from_db()

    async def list_monitors(self) -> list[dict[str, Any]]:
        """列出所有监控任务（以数据库为准，合并调度器的下次运行时间）。

        Returns:
            list[dict]: 任务列表。
        """
        from app.database import async_session_factory
        from app.models.monitor_job import MonitorJob
        from sqlalchemy import select

        jobs = {job.id: job for job in self._scheduler.get_jobs()}

        try:
            async with async_session_factory() as session:
                result = await session.execute(
                    select(MonitorJob).order_by(MonitorJob.created_at.desc())
                )
                rows = result.scalars().all()
        except Exception as exc:
            logger.error("Failed to list monitors from db: %s", exc)
            rows = []

        monitors = []
        for row in rows:
            job = jobs.get(str(row.id))
            monitors.append({
                "id": str(row.id),
                "name": f"monitor_{row.competitors[0]['name']}" if row.competitors else "monitor_unknown",
                "competitors": [c.get("name", "") for c in row.competitors or []],
                "schedule": row.schedule_cron,
                "notify_channels": row.notify_channels or [],
                "next_run": str(job.next_run_time) if job else None,
                "trigger": str(job.trigger) if job else row.schedule_cron,
                "last_run_at": row.last_run_at.isoformat() if row.last_run_at else None,
                "priority": row.priority or "normal",
            })
        return monitors

    # -----------------------------------------------------------------------
    # 数据库持久化
    # -----------------------------------------------------------------------

    @staticmethod
    async def _persist_job(config: MonitorConfig) -> None:
        """将监控任务配置写入数据库。"""
        from uuid import UUID

        from app.database import async_session_factory
        from app.models.monitor_job import MonitorJob

        async with async_session_factory() as session:
            job = MonitorJob(
                id=UUID(config.job_id),
                competitors=config.competitors,
                schedule_cron=config.schedule_cron,
                notify_channels=config.notify_channels,
                focus=config.focus,
                model_name=config.model_name,
                priority=config.priority,
            )
            session.add(job)
            await session.commit()

    @staticmethod
    async def _delete_job(job_id: str) -> bool:
        """从数据库删除监控任务。

        Returns:
            bool: 是否删除了数据库记录。
        """
        from uuid import UUID

        from app.database import async_session_factory
        from app.models.monitor_job import MonitorJob
        from sqlalchemy import delete as sql_delete

        try:
            uid = UUID(job_id)
        except ValueError:
            return False

        try:
            async with async_session_factory() as session:
                result = await session.execute(
                    sql_delete(MonitorJob).where(MonitorJob.id == uid)
                )
                await session.commit()
                return result.rowcount > 0
        except Exception as exc:
            logger.error("Failed to delete monitor job %s from db: %s", job_id, exc)
            return False

    @staticmethod
    async def _load_snapshot(job_id: str) -> dict[str, Any]:
        """从数据库读取监控任务的历史快照（变化检测基线）。

        Args:
            job_id: 监控任务 ID。

        Returns:
            dict: 上一轮采集结果 {竞品名: 采集数据}，无历史返回空 dict。
        """
        from uuid import UUID

        from app.database import async_session_factory
        from app.models.monitor_job import MonitorJob
        from sqlalchemy import select

        try:
            uid = UUID(job_id)
        except ValueError:
            return {}

        try:
            async with async_session_factory() as session:
                result = await session.execute(
                    select(MonitorJob).where(MonitorJob.id == uid)
                )
                row = result.scalar_one_or_none()
                return dict(row.last_snapshot or {}) if row else {}
        except Exception as exc:
            logger.error("Failed to load snapshot for job %s: %s", job_id, exc)
            return {}

    @staticmethod
    async def _update_snapshot(job_id: str, snapshot: dict[str, Any]) -> None:
        """更新数据库中监控任务的历史快照和最近执行时间。"""
        from uuid import UUID

        from app.database import async_session_factory
        from app.models.monitor_job import MonitorJob
        from sqlalchemy import select

        try:
            uid = UUID(job_id)
        except ValueError:
            return

        try:
            async with async_session_factory() as session:
                result = await session.execute(
                    select(MonitorJob).where(MonitorJob.id == uid)
                )
                row = result.scalar_one_or_none()
                if row:
                    row.last_snapshot = snapshot
                    row.last_run_at = datetime.now(timezone.utc)
                    await session.commit()
        except Exception as exc:
            logger.error("Failed to update snapshot for job %s: %s", job_id, exc)

    # -----------------------------------------------------------------------
    # 监控执行逻辑
    # -----------------------------------------------------------------------

    def _execute_monitor(self, config: MonitorConfig) -> None:
        """调度器触发入口 — 把监控任务投递到 Celery worker 执行。

        实际执行（采集 → 分析 → 变化检测 → 快照落库 → 通知）在
        `run_monitor_task` 中完成，避免阻塞调度器进程。

        Args:
            config: 监控任务配置。
        """
        logger.info("Monitor triggered, dispatching: %s", config.job_id)

        try:
            from app.services.celery_tasks import run_monitor_task

            run_monitor_task.delay(config.model_dump())
            logger.info("Monitor %s dispatched to Celery", config.job_id)
        except Exception as exc:
            logger.error("Failed to dispatch monitor %s: %s", config.job_id, exc)

    @staticmethod
    async def _save_alerts(job_id: str, changes: list[dict[str, Any]]) -> None:
        """将检测到的变化写入数据库。

        Args:
            job_id: 监控任务 ID。
            changes: 变化列表（每项含 type/competitor/detail/severity）。
        """
        try:
            from uuid import uuid4

            from app.database import async_session_factory
            from app.models.monitor_alert import MonitorAlert

            async with async_session_factory() as session:
                for change in changes:
                    alert = MonitorAlert(
                        id=uuid4(),
                        job_id=job_id,
                        competitor_name=change.get("competitor", ""),
                        change_type=change.get("type", "unknown"),
                        detail=change.get("detail", ""),
                        severity=change.get("severity", "medium"),
                    )
                    session.add(alert)
                await session.commit()
            logger.info("Saved %d monitor alerts for job %s", len(changes), job_id)
        except Exception as exc:
            logger.error("Failed to save monitor alerts: %s", exc)

    # -----------------------------------------------------------------------
    # 变化检测
    # -----------------------------------------------------------------------

    @staticmethod
    def _detect_changes(
        current: dict[str, Any],
        previous: dict[str, Any],
    ) -> list[dict[str, Any]]:
        """对比当前数据和历史快照，检测关键变化。

        Args:
            current: 当前采集结果 {竞品名: {...}}。
            previous: 上一轮采集结果。

        Returns:
            list[dict]: 检测到的变化列表。
        """
        changes: list[dict[str, Any]] = []

        # 首轮无历史基线：所有"新内容"都是基线本身，不构成变化，直接不对比
        if not previous:
            return changes

        for comp_name, curr_data in current.items():
            prev = previous.get(comp_name, {})

            # 规则 1: 价格变动 > 15%
            curr_pricing = curr_data.get("pricing", []) if isinstance(curr_data, dict) else []
            prev_pricing = prev.get("pricing", []) if isinstance(prev, dict) else []
            price_changes = SchedulerService._check_price_changes(
                curr_pricing, prev_pricing, comp_name
            )
            changes.extend(price_changes)

            # 规则 2: 新功能上线
            curr_features = SchedulerService._extract_feature_names(curr_data)
            prev_features = SchedulerService._extract_feature_names(prev)
            new_features = set(curr_features) - set(prev_features)
            if new_features and prev_features:  # 有历史数据才对比
                changes.append({
                    "type": "new_feature",
                    "competitor": comp_name,
                    "detail": f"检测到 {len(new_features)} 个新功能: {', '.join(list(new_features)[:5])}",
                    "severity": "medium",
                })

            # 规则 3: 重大负面舆情
            curr_sentiment = curr_data.get("user_sentiment", {}) if isinstance(curr_data, dict) else {}
            prev_sentiment = prev.get("user_sentiment", {}) if isinstance(prev, dict) else {}
            sentiment_change = SchedulerService._check_sentiment_shift(
                curr_sentiment, prev_sentiment, comp_name
            )
            if sentiment_change:
                changes.append(sentiment_change)

            # 规则 4: 融资/并购事件
            curr_news = curr_data.get("latest_news", []) if isinstance(curr_data, dict) else []
            prev_news_titles = {
                n.get("title", "") for n in (prev.get("latest_news", []) if isinstance(prev, dict) else [])
            }
            funding_keywords = ["融资", "funding", "收购", "acquire", "并购", "IPO", "上市"]
            for news in curr_news:
                title = news.get("title", "")
                if title not in prev_news_titles:
                    if any(kw in title.lower() for kw in funding_keywords):
                        changes.append({
                            "type": "funding_event",
                            "competitor": comp_name,
                            "detail": f"融资/并购事件: {title}",
                            "severity": "high",
                        })

        return changes

    @staticmethod
    def _check_price_changes(
        curr_pricing: list[dict],
        prev_pricing: list[dict],
        comp_name: str,
    ) -> list[dict[str, Any]]:
        """检测定价变动超过阈值的套餐。

        Args:
            curr_pricing: 当前定价列表。
            prev_pricing: 历史定价列表。
            comp_name: 竞品名称。

        Returns:
            list[dict]: 价格变动事件列表。
        """
        changes: list[dict[str, Any]] = []
        # 简单实现 — 按套餐名匹配对比
        curr_map = {p.get("plan", ""): p.get("price", "") for p in curr_pricing}
        prev_map = {p.get("plan", ""): p.get("price", "") for p in prev_pricing}

        for plan_name, curr_price_str in curr_map.items():
            prev_price_str = prev_map.get(plan_name)
            if not prev_price_str or not curr_price_str:
                continue

            # 提取数字（简化处理，实际应用需要更鲁棒的解析）
            try:
                curr_val = float("".join(c for c in curr_price_str if c.isdigit() or c == "."))
                prev_val = float("".join(c for c in prev_price_str if c.isdigit() or c == "."))
                if prev_val == 0:
                    continue
                change_pct = abs(curr_val - prev_val) / prev_val
                if change_pct > PRICE_CHANGE_THRESHOLD:
                    direction = "上涨" if curr_val > prev_val else "下降"
                    changes.append({
                        "type": "price_change",
                        "competitor": comp_name,
                        "detail": f"套餐 '{plan_name}' 价格{direction} {change_pct * 100:.0f}% "
                                   f"({prev_price_str} → {curr_price_str})",
                        "severity": "high" if change_pct > 0.3 else "medium",
                    })
            except (ValueError, IndexError):
                continue

        return changes

    @staticmethod
    def _check_sentiment_shift(
        curr_sentiment: dict[str, Any],
        prev_sentiment: dict[str, Any],
        comp_name: str,
    ) -> dict[str, Any] | None:
        """检测用户口碑的显著变化。

        Args:
            curr_sentiment: 当前情感数据。
            prev_sentiment: 历史情感数据。
            comp_name: 竞品名称。

        Returns:
            dict | None: 情感变化事件，无显著变化返回 None。
        """
        curr_rating = curr_sentiment.get("avg_rating", 0) if isinstance(curr_sentiment, dict) else 0
        prev_rating = prev_sentiment.get("avg_rating", 0) if isinstance(prev_sentiment, dict) else 0

        if isinstance(curr_rating, str) and curr_rating.replace(".", "").isdigit():
            curr_rating = float(curr_rating)
        if isinstance(prev_rating, str) and prev_rating.replace(".", "").isdigit():
            prev_rating = float(prev_rating)

        try:
            curr_val, prev_val = float(curr_rating), float(prev_rating)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return None

        if prev_val > 0 and abs(curr_val - prev_val) >= 1.0:
            direction = "上升" if curr_val > prev_val else "下降"
            return {
                "type": "sentiment_shift",
                "competitor": comp_name,
                "detail": f"用户评分{direction} {abs(curr_val - prev_val):.1f} 分 "
                           f"({prev_val:.1f} → {curr_val:.1f})",
                "severity": "high" if curr_val < prev_val else "medium",
            }
        return None

    @staticmethod
    def _extract_feature_names(data: dict[str, Any]) -> list[str]:
        """从采集数据中提取功能名称列表。

        Args:
            data: 采集的数据。

        Returns:
            list[str]: 功能名称列表。
        """
        features: list[str] = []
        if not isinstance(data, dict):
            return features
        products = data.get("products", [])
        for p in products if isinstance(products, list) else []:
            if isinstance(p, dict):
                features.extend(p.get("key_features", []))
        return features

    # -----------------------------------------------------------------------
    # 通知推送
    # -----------------------------------------------------------------------

    @staticmethod
    async def _send_notifications(
        config: MonitorConfig,
        changes: list[dict[str, Any]],
        job_id: str,
        advice: str = "",
    ) -> None:
        """向配置的通知渠道推送变化摘要（可选附带行动建议，R2.1）。

        Args:
            config: 监控配置。
            changes: 检测到的变化列表。
            job_id: 监控任务 ID。
            advice: 可选，LLM 生成的"影响判断 + 建议动作"。
        """
        if not changes:
            return

        # 构建通知消息
        change_lines = []
        for c in changes:
            emoji = {"high": "🔴", "medium": "🟡", "low": "🟢"}.get(c.get("severity", "low"), "⚪")
            change_lines.append(
                f"{emoji} **{c['type']}** — {c['competitor']}\n"
                f"> {c['detail']}"
            )

        summary = (
            f"## 📡 竞品监控警报\n\n"
            f"检测到 **{len(changes)}** 项关键变化:\n\n"
            + "\n\n".join(change_lines)
        )

        # R2.1：附上行动建议（若有）
        if advice:
            summary += f"\n\n## 💡 行动建议\n{advice}"

        summary += f"\n\n---\n*监控任务: {job_id} | {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}*"

        # 飞书通知
        if "feishu" in config.notify_channels and settings.feishu_webhook_url:
            await SchedulerService._send_feishu(settings.feishu_webhook_url, summary)

        # 钉钉通知
        if "dingtalk" in config.notify_channels and settings.dingtalk_webhook_url:
            await SchedulerService._send_dingtalk(settings.dingtalk_webhook_url, summary)

        logger.info("Notifications sent for %s: %d changes", job_id, len(changes))

    @staticmethod
    async def _post_with_retry(url: str, payload: dict, *, name: str, retries: int = 3) -> bool:
        """带重试的 Webhook POST（R5.3 通知失败重试）。

        Args:
            url: Webhook URL。
            payload: 请求体。
            name: 通知渠道名（日志用）。
            retries: 最大重试次数。

        Returns:
            bool: 是否成功。
        """
        import asyncio

        import httpx

        for attempt in range(1, retries + 1):
            try:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(url, json=payload)
                if resp.status_code < 400:
                    logger.info("%s notification sent: HTTP %s", name, resp.status_code)
                    return True
                logger.warning(
                    "%s notification HTTP %s (attempt %d/%d)", name, resp.status_code, attempt, retries
                )
            except Exception as exc:
                logger.warning(
                    "%s notification failed (attempt %d/%d): %s", name, attempt, retries, exc
                )
            if attempt < retries:
                await asyncio.sleep(1.5 * attempt)  # 指数退避
        logger.error("%s notification failed after %d attempts", name, retries)
        return False

    @staticmethod
    async def _send_feishu(webhook_url: str, content: str) -> None:
        """发送飞书机器人消息（带重试）。

        Args:
            webhook_url: 飞书 Webhook URL。
            content: Markdown 格式的消息内容。
        """
        await SchedulerService._post_with_retry(
            webhook_url,
            {
                "msg_type": "interactive",
                "card": {
                    "header": {
                        "title": {"tag": "plain_text", "content": "竞品监控警报"},
                        "template": "red",
                    },
                    "elements": [
                        {
                            "tag": "markdown",
                            "content": content[:4000],  # 飞书消息长度限制
                        }
                    ],
                },
            },
            name="Feishu",
        )

    @staticmethod
    async def _send_dingtalk(webhook_url: str, content: str) -> None:
        """发送钉钉机器人消息（带重试）。

        Args:
            webhook_url: 钉钉 Webhook URL。
            content: Markdown 格式的消息内容。
        """
        await SchedulerService._post_with_retry(
            webhook_url,
            {
                "msgtype": "markdown",
                "markdown": {
                    "title": "竞品监控警报",
                    "text": content[:4000],
                },
            },
            name="DingTalk",
        )
