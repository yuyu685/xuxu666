"""外部依赖熔断器 — 连续失败自动跳过，冷却后重试。

竞品情报依赖多个外部数据源（Firecrawl、Tavily、DeepSeek 等），
任一源持续失败时不应反复重试拖慢采集，而应快速熔断并降级到备用源。

状态机:
- 关闭（正常）: 允许调用；连续失败达到阈值 → 打开
- 打开（熔断）: 拒绝调用（跳过该源）进入冷却期
- 冷却结束 → 半开: 允许一次探测调用；成功则关闭，失败则重新冷却
"""

from __future__ import annotations

import logging
import threading
import time

logger = logging.getLogger(__name__)


class CircuitBreaker:
    """简单的线程安全熔断器。"""

    def __init__(self, name: str, failure_threshold: int = 3, cooldown_seconds: float = 120.0):
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    def allow(self) -> bool:
        """是否允许发起调用。

        熔断打开且仍在冷却期 → False（跳过该源）；
        冷却期结束 → 半开，放行一次探测。
        """
        with self._lock:
            if self._failures < self.failure_threshold:
                return True
            if self._opened_at is not None and time.monotonic() - self._opened_at >= self.cooldown_seconds:
                # 半开：放行一次
                return True
            return False

    def record_success(self) -> None:
        """调用成功：关闭熔断。"""
        with self._lock:
            if self._failures >= self.failure_threshold:
                logger.info("Circuit breaker %s closed", self.name)
            self._failures = 0
            self._opened_at = None

    def record_failure(self) -> None:
        """调用失败：累积失败次数，达到阈值则打开熔断。"""
        with self._lock:
            self._failures += 1
            if self._failures == self.failure_threshold:
                self._opened_at = time.monotonic()
                logger.warning(
                    "Circuit breaker %s OPEN after %d failures (cooldown=%ss)",
                    self.name,
                    self.failure_threshold,
                    self.cooldown_seconds,
                )

    @property
    def is_open(self) -> bool:
        with self._lock:
            return self._failures >= self.failure_threshold


# 各外部数据源的熔断器实例
firecrawl_breaker = CircuitBreaker("firecrawl", failure_threshold=3, cooldown_seconds=120)
tavily_breaker = CircuitBreaker("tavily", failure_threshold=3, cooldown_seconds=120)
playwright_breaker = CircuitBreaker("playwright", failure_threshold=3, cooldown_seconds=120)
