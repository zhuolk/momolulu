from datetime import datetime, timedelta

from pet.lock_sleep import LockSleepTracker


BASE = datetime(2026, 10, 20, 9, 0, 0)


def test_lock_must_last_three_minutes_before_sleeping():
    tracker = LockSleepTracker()

    assert tracker.poll(BASE, True) is False
    assert tracker.poll(BASE + timedelta(seconds=179), True) is False
    assert tracker.poll(BASE + timedelta(seconds=180), True) is True


def test_due_signal_stays_true_while_locked_until_slept():
    tracker = LockSleepTracker()

    assert tracker.poll(BASE, True) is False
    assert tracker.poll(BASE + timedelta(minutes=3), True) is True
    assert tracker.poll(BASE + timedelta(minutes=4), True) is True


def test_unlock_before_deadline_restarts_the_three_minutes():
    tracker = LockSleepTracker()
    tracker.poll(BASE, True)

    assert tracker.poll(BASE + timedelta(seconds=100), False) is False
    assert tracker.poll(BASE + timedelta(seconds=150), True) is False
    assert tracker.poll(BASE + timedelta(seconds=329), True) is False
    assert tracker.poll(BASE + timedelta(seconds=330), True) is True


def test_unknown_lock_state_does_not_reset_or_interrupt_the_timer():
    tracker = LockSleepTracker()
    tracker.poll(BASE, True)

    assert tracker.poll(BASE + timedelta(seconds=100), None) is False
    assert tracker.poll(BASE + timedelta(seconds=179), True) is False
    assert tracker.poll(BASE + timedelta(seconds=180), True) is True
    assert tracker.poll(BASE + timedelta(seconds=181), None) is False


def test_unlock_clears_due_signal_without_waking_and_next_lock_is_fresh():
    tracker = LockSleepTracker()
    assert tracker.poll(BASE, True) is False
    assert tracker.poll(BASE + timedelta(minutes=3), True) is True

    # 解锁只清掉锁屏计时，不发出任何「醒来」信号。
    assert tracker.poll(BASE + timedelta(minutes=4), False) is False
    assert tracker.poll(BASE + timedelta(minutes=4, seconds=1), False) is False

    later = BASE + timedelta(minutes=10)
    assert tracker.poll(later, True) is False
    assert tracker.poll(later + timedelta(seconds=180), True) is True
