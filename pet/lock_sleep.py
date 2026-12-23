"""电脑锁屏后的自动入睡计时（不依赖 Qt 和系统 API，方便单测）。"""

from __future__ import annotations

from datetime import datetime, timedelta


LOCK_SLEEP_DELAY_SECONDS = 180


class LockSleepTracker:
    """连续锁屏满三分钟就报告可以自动入睡；解锁只清计时，不报告醒来。"""

    def __init__(self, delay_seconds: float = LOCK_SLEEP_DELAY_SECONDS):
        self._delay = timedelta(seconds=delay_seconds)
        self._locked_at: datetime | None = None

    def poll(self, now: datetime, locked: bool | None) -> bool:
        """锁屏连续满三分钟时返回 True，否则 False。

        解锁清掉本次计时，下次锁屏重新计；``None`` 表示系统查询失败或状态未知，
        保持原计时，既不重置也不误触发。
        """
        if locked is None:
            return False
        if locked:
            if self._locked_at is None:
                self._locked_at = now
            return now - self._locked_at >= self._delay
        self._locked_at = None
        return False
