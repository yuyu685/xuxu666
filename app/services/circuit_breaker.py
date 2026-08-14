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
        self._half_open_probe = False  # 半开态是否已有探测请求在途
        self._lock = threading.Lock()

    def allow(self) -> bool:
        """是否允许发起调用。

        - 关闭态：正常放行
        - 打开态（冷却中）：拒绝
        - 半开态（冷却结束）：只放行一个探测请求，其余拒绝，
          直到探测结果回来决定闭合或重新断开
        """
        with self._lock:
            if self._failures < self.failure_threshold:
                return True  # 关闭态
            if self._opened_at is None:
                return False
            if time.monotonic() - self._opened_at < self.cooldown_seconds:
                return False  # 打开态，冷却中
            # 半开态：仅放行一个探测请求
            if self._half_open_probe:
                return False  # 已有探测在途，其余拒绝
            self._half_open_probe = True
            return True

    def record_success(self) -> None:
        """调用成功：关闭熔断。"""
        with self._lock:
            if self._failures >= self.failure_threshold:
                logger.info("Circuit breaker %s closed", self.name)
            self._failures = 0
            self._opened_at = None
            self._half_open_probe = False

    def record_failure(self) -> None:
        """调用失败：关闭态累积失败至阈值打开；半开态探测失败则立即重新冷却。"""
        with self._lock:
            self._failures += 1
            if self._half_open_probe:
                # 半开探测失败 → 重新打开（重新冷却），不再放行
                self._half_open_probe = False
                self._opened_at = time.monotonic()
                if self._failures < self.failure_threshold:
                    self._failures = self.failure_threshold
                logger.warning("Circuit breaker %s re-opened after failed probe", self.name)
            elif self._failures == self.failure_threshold:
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
