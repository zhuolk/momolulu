import copy
from datetime import datetime, timedelta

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


def test_low_threshold_does_not_notify_until_it_recovers(qapp):
    anims = []
    m, notes, _, clock, _ = make(
        mood=5, animate=lambda category, duration_ms: anims.append((category, duration_ms))
    )

    clock.adv(hours=1)
    m.tick(clock())
    assert notes == []
    mood_anims = [item for item in anims if item[0] == "unhappy-idle"]
    assert mood_anims == [("unhappy-idle", 6000)]

    clock.adv(hours=1)
    m.tick(clock())
    assert notes == []
    assert [item for item in anims if item[0] == "unhappy-idle"] == [("unhappy-idle", 6000)]

    m.feed(satiety=0, mood=60)  # 补到警戒线以上 → 重新武装
    clock.adv(hours=20)
    m.tick(clock())
    assert notes == []
    mood_anims = [item for item in anims if item[0] == "unhappy-idle"]
    assert mood_anims == [("unhappy-idle", 6000), ("unhappy-idle", 6000)]


def test_every_low_vital_animates_without_notifying(qapp):
    anims = []
    m, notes, _, clock, _ = make(
        mood=5,
        energy=5,
        satiety=5,
        animate=lambda category, duration_ms: anims.append((category, duration_ms)),
    )
    clock.adv(hours=1)
    m.tick(clock())
    assert notes == []
    assert anims == [("unhappy-idle", 6000), ("tired-idle", 6000), ("eat", 6000)]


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
