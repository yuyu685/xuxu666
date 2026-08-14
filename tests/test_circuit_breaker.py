"""熔断器单元测试。"""

from __future__ import annotations

import time

from app.services.circuit_breaker import CircuitBreaker


class TestCircuitBreaker:
    def test_allow_by_default(self):
        cb = CircuitBreaker("test")
        assert cb.allow() is True

    def test_opens_after_threshold_failures(self):
        cb = CircuitBreaker("test", failure_threshold=3, cooldown_seconds=60)
        for _ in range(3):
            cb.record_failure()
        assert cb.is_open is True
        assert cb.allow() is False  # 冷却期内拒绝

    def test_closes_on_success(self):
        cb = CircuitBreaker("test", failure_threshold=2, cooldown_seconds=60)
        cb.record_failure()
        cb.record_failure()
        assert cb.is_open is True
        cb.record_success()
        assert cb.is_open is False
        assert cb.allow() is True

    def test_half_open_after_cooldown(self):
        cb = CircuitBreaker("test", failure_threshold=1, cooldown_seconds=0.01)
        cb.record_failure()
        assert cb.allow() is False
        time.sleep(0.02)  # 冷却结束
        assert cb.allow() is True  # 半开放行一次

    def test_half_open_only_single_probe(self):
        """半开态只放行一个探测请求，其余请求仍拒绝。"""
        cb = CircuitBreaker("test", failure_threshold=1, cooldown_seconds=0.01)
        cb.record_failure()
        time.sleep(0.02)  # 冷却结束，进入半开
        assert cb.allow() is True   # 第一个请求 = 探测
        assert cb.allow() is False  # 探测在途，其余拒绝

    def test_half_open_probe_failure_reopens(self):
        """半开探测失败后重新冷却，不再放行。"""
        cb = CircuitBreaker("test", failure_threshold=1, cooldown_seconds=0.01)
        cb.record_failure()
        time.sleep(0.02)  # 冷却结束，半开
        assert cb.allow() is True   # 探测放行
        cb.record_failure()         # 探测失败
        assert cb.allow() is False  # 重新冷却，拒绝
