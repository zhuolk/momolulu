import copy
from datetime import datetime, timedelta

import pytest

from modules.base import ModuleContext
from modules.vitals import Vitals
from pet.config import DEFAULTS


class Clock:
    def __init__(self):
        self.now = datetime(2026, 11, 14, 9, 0, 0)

    def __call__(self):
        return self.now

    def adv(self, **kw):
        self.now += timedelta(**kw)


def make(animate=None, **overrides):
    cfg = copy.deepcopy(DEFAULTS)
    cfg["modules"]["vitals"].update(overrides)
    notes, saved = [], []
    ctx = ModuleContext(
        lambda text, category, duration_ms: notes.append((text, category)),
        lambda text: None,
        cfg,
        lambda: saved.append(True),
        animate,
    )
    clock = Clock()
    module = Vitals(ctx, clock=clock)
    module.enable()
    return module, notes, saved, clock, cfg


def test_starts_from_configured_values(qapp):
    m, *_ = make()
    assert (m.mood, m.energy, m.satiety) == (80.0, 80.0, 80.0)


def test_decays_by_the_hour_while_online(qapp):
    m, _, _, clock, _ = make()
    clock.adv(hours=1)
    m.tick(clock())
    assert m.mood == 74.0      # 80 - 6
    assert m.energy == 72.0    # 80 - 8
    assert m.satiety == 70.0   # 80 - 10


def test_working_speeds_up_mood_decay_only(qapp):
    m, _, _, clock, _ = make()
    m.set_working(True)
    clock.adv(hours=1)
    m.tick(clock())
    assert m.mood == 68.0      # 80 - 6*2（上班更耗心情）
    assert m.energy == 72.0    # 80 - 8：活力不受上班影响
    assert m.satiety == 70.0   # 饱腹不受上班影响


def test_bricklaying_speeds_up_energy_decay_only(qapp):
    m, _, _, clock, _ = make()
    m.set_bricklaying(True)
    clock.adv(hours=1)
    m.tick(clock())
    assert m.mood == 74.0      # 80 - 6：心情不受搬砖影响
    assert m.energy == 64.0    # 80 - 8*2（搬砖更耗活力）
    assert m.satiety == 70.0


def test_sleeping_recovers_energy_instead_of_draining_it(qapp):
    m, _, _, clock, _ = make(energy=40)
    m.set_sleeping(True)
    clock.adv(hours=1)
    m.tick(clock())
    assert m.energy == 70.0    # 40 + 30
    assert m.mood == 74.0      # 睡觉不影响其它两项


def test_values_clamp_at_zero_and_hundred(qapp):
    m, _, _, clock, _ = make(mood=3, energy=95)
    m.set_sleeping(True)
    clock.adv(hours=5)
    m.tick(clock())
    assert m.mood == 0.0                       # 不会变负数
    assert m.energy == 100.0                   # 封顶 100
    assert 0.0 <= m.satiety <= 100.0


def test_offline_time_is_not_deducted(qapp):
    """停用（相当于噜噜没在跑）期间不衰减。"""
    m, _, _, clock, _ = make()
    m.set_enabled(False)
    clock.adv(hours=5)
    m.tick(clock())
    assert m.mood == 80.0 and m.energy == 80.0 and m.satiety == 80.0


def test_feed_raises_satiety_and_mood_capped_at_hundred(qapp):
    m, _, _, clock, _ = make(satiety=20, mood=95)
    m.feed(satiety=10, mood=10)
    assert m.satiety == 30.0
    assert m.mood == 100.0


@pytest.mark.parametrize(
    ("field", "category"),
    [
        ("mood", "unhappy-idle"),
        ("energy", "tired-idle"),
        ("satiety", "hungry-idle"),
    ],
)
def test_low_vital_stays_reported_until_it_recovers(qapp, field, category):
    anims = []
    m, notes, _, clock, _ = make(
        animate=lambda value, duration_ms: anims.append((value, duration_ms)),
        **{field: 5},
    )
    clock.adv(seconds=1)
    m.tick(clock())

    assert m.low_category == category
    assert notes == [] and anims == []  # 转为持续待机状态，不再插播一次性表情

    clock.adv(seconds=60)
    m.tick(clock())
    assert m.low_category == category  # 低值持续期间一直保留，不会过几秒消失

    setattr(m, f"_{field}", 29.0)
    m.feed(satiety=0, mood=0)
    assert m.low_category == category  # 回到警戒线之前保持原状态，避免临界抖动

    setattr(m, f"_{field}", 30.0)
    m.feed(satiety=0, mood=0)
    assert m.low_category is None

    setattr(m, f"_{field}", 9.0)
    m.feed(satiety=0, mood=0)
    assert m.low_category == category  # 恢复后再次跌破可重新进入


def test_multiple_low_vitals_use_a_stable_priority(qapp):
    m, notes, _, clock, _ = make(mood=5, energy=5, satiety=5)
    clock.adv(seconds=1)
    m.tick(clock())
    assert m.low_categories == ("unhappy-idle", "tired-idle", "hungry-idle")
    assert m.low_category == "unhappy-idle"
    assert notes == []

    m.feed(satiety=0, mood=60)
    assert m.low_categories == ("tired-idle", "hungry-idle")
    assert m.low_category == "tired-idle"


def test_values_are_written_back_to_config(qapp):
    m, _, saved, clock, cfg = make()
    clock.adv(hours=1)
    m.tick(clock())
    assert cfg["modules"]["vitals"]["mood"] == 74
    assert cfg["modules"]["vitals"]["energy"] == 72
    assert saved  # 60 秒节流：这一跳已经超时，应落盘一次


def test_status_text_rounds_values(qapp):
    m, *_ = make()
    assert m.status_text() == "心情 80 · 活力 80 · 饱腹 80"
