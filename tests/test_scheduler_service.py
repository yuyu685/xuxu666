"""调度器时区单元测试 — 防止监控 cron 按 UTC 解释导致错 8 小时。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from apscheduler.triggers.cron import CronTrigger

from app.services.scheduler_service import SCHED_TIMEZONE


def _now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


class TestCronTimezone:
    def test_cron_trigger_uses_shanghai_timezone(self):
        """CronTrigger 必须显式指定 Asia/Shanghai，否则监控不会在预期时间触发。"""
        trigger = CronTrigger.from_crontab("30 20 * * *", timezone=SCHED_TIMEZONE)
        next_run = trigger.get_next_fire_time(None, _now_utc())
        assert next_run is not None
        # Asia/Shanghai = UTC+8，且时刻为本地 20:30
        assert next_run.utcoffset() == timedelta(hours=8)
        assert next_run.hour == 20
        assert next_run.minute == 30

    def test_default_cron_trigger_is_utc(self):
        """未指定时区的 CronTrigger 默认 UTC —— 这是旧代码错 8 小时的根源。"""
        trigger = CronTrigger.from_crontab("30 20 * * *")
        next_run = trigger.get_next_fire_time(None, _now_utc())
        assert next_run is not None
        # 默认 UTC，偏移为 0；与 SCHED_TIMEZONE 差 8 小时
        assert next_run.utcoffset() == timedelta(hours=0)
