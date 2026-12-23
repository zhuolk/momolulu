import copy
from datetime import datetime, timedelta
from pet.behavior import Behavior, PRIORITY_AUTO, PRIORITY_MODULE, PRIORITY_USER
from pet.config import DEFAULTS

# 待机随机小动作可能落到的状态（`_AUTO_ACTIONS` 各分类的大写名）
_AUTO_STATES = ("WANDER",)


class FakeSprite:
    def __init__(self):
        self.played = []
        self.resume_flags = []
        self.remember_flags = []
        self.frozen = False
        self.freeze_calls = 0
        self.unfreeze_calls = 0

    def play(self, category, *, resume=False, remember=True):
        self.played.append(category)
        self.resume_flags.append(resume)
        self.remember_flags.append(remember)
        return True

    def freeze(self):
        self.frozen = True
        self.freeze_calls += 1

    def unfreeze(self):
        self.frozen = False
        self.unfreeze_calls += 1


class NoSleepSprite(FakeSprite):
    """除 `sleep` 外都有素材（线上 `sleep` 分类目前是空的）。"""

    def play(self, category, *, resume=False, remember=True):
        self.played.append(category)
        self.resume_flags.append(resume)
        self.remember_flags.append(remember)
        return category != "sleep"


class Clock:
    def __init__(self): self.now = datetime(2026, 10, 20, 9, 0, 0)
    def __call__(self): return self.now
    def adv(self, **kw): self.now += timedelta(**kw)


def make(config=None, *, direction=None, sprite=None):
    clock, sp = Clock(), sprite if sprite is not None else FakeSprite()

    def _direction():
        return direction() if callable(direction) else direction

    b = Behavior(sp, config or DEFAULTS, clock=clock, idle_move_direction=_direction)
    b.start()
    return b, sp, clock


def test_starts_in_idle_playing_idle(qapp):
    b, sp, _ = make()
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_module_event_overrides_auto_and_blocks_lower(qapp):
    b, sp, _ = make()
    b.request("walk", PRIORITY_AUTO)
    assert b.request("eat", PRIORITY_MODULE) is True and b.state == "EAT"
    assert b.request("walk", PRIORITY_AUTO) is False and b.state == "EAT"


def test_user_overrides_auto_but_not_module(qapp):
    b, sp, _ = make()
    b.request("walk", PRIORITY_AUTO)
    assert b.request("happy", PRIORITY_USER) is True and b.state == "HAPPY"
    b.request("eat", PRIORITY_MODULE)
    assert b.request("happy", PRIORITY_USER) is False and b.state == "EAT"


def test_event_state_returns_to_idle_on_finish_or_timeout(qapp):
    b, sp, clock = make()
    b.request("eat", PRIORITY_MODULE, once=True)
    b.on_play_finished("eat")
    assert b.state == "IDLE"
    b.request("eat", PRIORITY_MODULE, once=True, max_ms=3000)
    clock.adv(seconds=4); b.tick(clock())
    assert b.state == "IDLE"


def test_drag_keeps_current_animation_playing_and_beats_module(qapp):
    b, sp, _ = make()
    b.request("eat", PRIORITY_MODULE)
    played = list(sp.played)
    b.on_drag_started()
    assert b.state == "DRAGGED" and sp.frozen is False
    assert sp.freeze_calls == 0  # 拖拽不能定格当前帧，要继续播放
    assert sp.played == played  # 不用「走动」素材代替被拎起来的画面
    b.request("walk", PRIORITY_AUTO)
    assert b.state == "DRAGGED"
    b.on_drag_finished()
    assert b.state == "IDLE" and sp.frozen is False
    assert sp.freeze_calls == sp.unfreeze_calls == 0


def test_waking_from_sleep_plays_awake_once(qapp):
    """睡觉时被叫醒：先插播一次「醒觉」，播完再回待机。"""
    b, sp, _ = make()
    b.request("sleep", PRIORITY_AUTO, once=False)
    assert b.state == "SLEEP"
    b.on_user_click()
    assert b.state == "AWAKE" and sp.played[-1] == "awake"
    b.on_play_finished("awake")
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_awake_ends_by_timer_when_the_asset_keeps_looping(qapp):
    """「醒觉」素材是可循环的（不会自己播完），靠状态计时器兜底回待机。"""
    b, sp, clock = make()
    b.request("sleep", PRIORITY_AUTO, once=False)
    b.request("happy", PRIORITY_USER, once=True, max_ms=3000)
    clock.adv(seconds=4); b.tick(clock())
    assert b.state == "IDLE"
    assert sp.played[-3:] == ["happy", "awake", "idle"]


def test_showup_returns_to_idle_after_finish(qapp):
    """刚露面：`showup` 播完就回待机（不再补一个「惊喜」）。"""
    b, sp, _ = make()
    assert b.play_showup() is True
    assert b.state == "SHOWUP" and sp.played[-1] == "showup"
    b.on_play_finished("showup")
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_soothe_waits_ten_seconds_of_sleep2_before_entering_sleep(qapp):
    """哄睡：`sleep1` 接 `sleep2`，`sleep2` 满十秒才正式进入睡眠。"""
    b, sp, clock = make()
    assert b.sleep() is True
    assert b.state == "SLEEP_PENDING" and sp.played[-1] == "sleep1"
    b.on_play_finished("sleep1")
    assert b.state == "SLEEP_PENDING" and sp.played[-1] == "sleep2"

    clock.adv(seconds=9)
    b.tick(clock())
    assert b.state == "SLEEP_PENDING" and sp.played[-1] == "sleep2"

    clock.adv(seconds=1)
    b.tick(clock())
    assert b.state == "SLEEP" and sp.played[-1] == "sleep"


def test_soothe_falls_back_to_the_loop_when_intro_is_missing(qapp):
    """没有入场素材时直接播 `sleep2`，满十秒仍要进入 `sleep`。"""

    class NoIntroSprite(FakeSprite):
        def play(self, category, *, resume=False, remember=True):
            self.played.append(category)
            self.resume_flags.append(resume)
            self.remember_flags.append(remember)
            return category != "sleep1"

    clock, sp = Clock(), NoIntroSprite()
    b = Behavior(sp, DEFAULTS, clock=clock)
    b.start()
    assert b.sleep() is True
    assert b.state == "SLEEP_PENDING" and sp.played[-1] == "sleep2"
    clock.adv(seconds=10)
    b.tick(clock())
    assert b.state == "SLEEP" and sp.played[-1] == "sleep"


def test_soothe_skips_missing_loop_and_enters_sleep_after_intro(qapp):
    """有入场和正式睡眠、缺 `sleep2` 时，不再卡在入场动画。"""

    class NoLoopSprite(FakeSprite):
        def play(self, category, *, resume=False, remember=True):
            self.played.append(category)
            self.resume_flags.append(resume)
            self.remember_flags.append(remember)
            return category != "sleep2"

    clock, sp = Clock(), NoLoopSprite()
    b = Behavior(sp, DEFAULTS, clock=clock)
    b.start()
    assert b.sleep() is True
    b.on_play_finished("sleep1")
    assert b.state == "SLEEP" and sp.played[-1] == "sleep"


def test_wake_cancels_pending_sleep_without_playing_awake(qapp):
    """还没正式睡着时点睡觉开关，直接取消哄睡，不补演醒觉。"""
    b, sp, clock = make()
    b.sleep()
    b.on_play_finished("sleep1")
    b.wake()
    assert b.state == "IDLE" and sp.played[-1] == "idle"
    assert "awake" not in sp.played
    clock.adv(seconds=61)
    b.tick(clock())
    assert b.state != "SLEEP"


def test_interrupting_pending_sleep_does_not_fire_the_old_timer(qapp):
    """哄睡前半段被提醒打断时，旧的十秒期限不能把随后待机强行切回睡眠。"""
    b, sp, clock = make()
    b.force_wander_chance(0.0)
    b.sleep()
    b.on_play_finished("sleep1")
    clock.adv(seconds=5)
    assert b.request("eat", PRIORITY_MODULE) is True
    assert b.state == "EAT" and "awake" not in sp.played
    b.on_play_finished("eat")
    assert b.state == "IDLE"

    clock.adv(seconds=6)
    b.tick(clock())
    assert b.state != "SLEEP" and "sleep" not in sp.played


def test_focus_mode_swaps_the_idle_category(qapp):
    """番茄钟专注期间待机素材换成 `think`，退出专注再换回 `idle`。"""
    b, sp, _ = make()
    b.set_idle_category("think")
    assert b.state == "THINK" and sp.played[-1] == "think"
    b.set_idle_category("idle")
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_focus_mode_keeps_the_idle_machinery_alive(qapp):
    """换成 `think` 后仍会到点自己触发小动作，不能把待机逻辑冻住。"""
    b, sp, clock = make()
    b.set_idle_category("think")
    b.force_wander_chance(0.0)  # 专测待机小动作：别掷成睡觉
    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_wander"][1] + 1)
    b.tick(clock())
    assert b.state in _AUTO_STATES


def test_work_modes_never_auto_sleep(qapp):
    for category in ("think", "work", "bricklay"):
        b, sp, clock = make()
        b.set_idle_category(category)
        b.force_wander_chance(1.0)
        clock.adv(hours=1)
        b.tick(clock())
        assert "sleep" not in sp.played


def test_click_plays_confuse_once_and_fast_click_plays_angry(qapp):
    b, sp, _ = make()
    b.on_user_click()
    assert b.state == "CONFUSE" and sp.played[-1] == "confuse"
    b.on_fast_click()
    assert b.state == "ANGRY"


def test_single_shot_sleep_asset_wakes_up_then_returns_to_idle(qapp):
    """睡觉素材标了「只播一次」时，播完等于睡醒：先演一次「醒觉」再回待机。"""
    b, sp, _ = make()
    b.request("sleep", PRIORITY_AUTO, once=False)
    b.on_play_finished("sleep")
    assert b.state == "AWAKE" and sp.played[-1] == "awake"
    b.on_play_finished("awake")
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_single_shot_idle_asset_keeps_playing_idle(qapp):
    """待机素材只播一次时接着挑下一个待机素材，画面不会停在末帧。"""
    b, sp, _ = make()
    b.on_play_finished("idle")
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_single_shot_stroll_asset_does_not_cut_the_walk_short(qapp):
    """散步素材只播一次也不能半路停下：一圈走完由 `on_stroll_finished` 收尾。"""
    b, sp, _ = make()
    b.request("stroll", PRIORITY_MODULE, once=False)
    b.on_play_finished("stroll")
    assert b.state == "STROLL"


def test_play_finished_from_a_stale_category_is_ignored(qapp):
    """已经被别的高优先级状态顶掉后，旧分类的「播完」不该把状态拽回待机。"""
    b, sp, _ = make()
    b.request("eat", PRIORITY_MODULE)
    b.on_drag_started()
    b.on_play_finished("eat")
    assert b.state == "DRAGGED"


def test_auto_wander_after_interval_and_user_activity_resets_sleep_timer(qapp):
    b, sp, clock = make()
    b.force_wander_chance(0.0)  # 先专测待机小动作：别掷成睡觉
    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_wander"][1] + 1)
    b.tick(clock())
    assert b.state in _AUTO_STATES   # 待机小动作：现在只剩走路
    b.on_user_click(); b.on_play_finished("confuse")
    b.force_wander_chance(1.0)      # 之后固定成「掷到睡觉」，验证 800s 还没到点
    clock.adv(seconds=800); b.tick(clock())
    assert b.state != "SLEEP"      # 用户操作重置了睡眠计时：800s < 900s 不应入睡


def test_sleep_after_long_idle(qapp):
    """待机超过 `idle_to_sleep` 后入睡（把随机判定固定成必睡）。"""
    b, sp, clock = make()
    b.force_wander_chance(1.0)
    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_sleep"] + 1)
    b.tick(clock())
    assert b.state == "SLEEP"


def test_missing_sleep_asset_keeps_the_calm_cadence(qapp):
    """没有睡觉素材时，不能每 tick 重掷：否则待满 15 分钟后动作会一个接一个连播。"""
    clock, sp = Clock(), NoSleepSprite()
    b = Behavior(sp, DEFAULTS, clock=clock)
    b.start()
    b.force_wander_chance(0.0)  # 固定成「掷到不睡」

    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_sleep"] + 1)
    for _ in range(50):
        b.tick(clock())
    assert b.state == "IDLE"  # 仍按 idle_to_wander 的节奏，没有连环换动作

    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_wander"][1] + 1)
    b.tick(clock())
    assert b.state in _AUTO_STATES


def test_auto_action_skips_categories_without_assets(qapp):
    """抽到的分类没素材（`walk` 现在只有 lulu_006，且已 enable=false）就接着抽下一个，不能白等一整个间隔。"""
    class SparseSprite(FakeSprite):
        def play(self, category, *, resume=False, remember=True):
            self.played.append(category)
            self.resume_flags.append(resume)
            self.remember_flags.append(remember)
            return category == "walk"

    clock, sp = Clock(), SparseSprite()
    b = Behavior(sp, DEFAULTS, clock=clock)
    b.start()
    b.force_wander_chance(0.0)  # 别掷成睡觉

    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_wander"][1] + 1)
    b.tick(clock())
    assert b.state == "WANDER"


def test_stop_freezes_transitions(qapp):
    b, sp, clock = make()
    b.stop(); b.force_wander_chance(1.0)
    clock.adv(seconds=9999); b.tick(clock())
    assert b.state == "IDLE"


def test_stroll_is_a_sustained_module_state(qapp):
    """散步是持续（`once=False`）的模块级状态：待机随机动作不能把它抢回 idle。"""
    b, sp, clock = make()
    assert b.request("stroll", PRIORITY_MODULE, once=False) is True
    assert b.state == "STROLL"
    b.force_wander_chance(1.0)
    clock.adv(seconds=9999); b.tick(clock())
    assert b.state == "STROLL"


def test_stroll_finished_returns_to_idle(qapp):
    b, sp, _ = make()
    b.request("stroll", PRIORITY_MODULE, once=False)
    b.on_stroll_finished()
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_stroll_finished_ignored_when_other_state_took_over(qapp):
    """被拖拽抢走后，散步的收尾回调不该把状态从别处拽回待机。"""
    b, sp, _ = make()
    b.request("stroll", PRIORITY_MODULE, once=False)
    b.on_drag_started()
    b.on_stroll_finished()
    assert b.state == "DRAGGED"


def test_interrupted_idle_resumes_same_asset(qapp):
    b, sp, _ = make()
    b.on_user_click()
    b.on_play_finished("confuse")
    assert b.state == "IDLE"
    assert sp.played == ["idle", "confuse", "idle"]
    assert sp.resume_flags == [False, False, True]


def test_drag_returns_to_idle_with_resume(qapp):
    b, sp, _ = make()
    b.on_drag_started()
    b.on_drag_finished()
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is True


def test_timeout_returns_to_idle_with_resume(qapp):
    b, sp, clock = make()
    b.request("eat", PRIORITY_MODULE, once=True, max_ms=3000)
    clock.adv(seconds=4)
    b.tick(clock())
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is True


def test_long_interruption_returns_to_idle_without_resume(qapp):
    """生日、唱歌等长场景结束回待机时重新随机，不能永久恢复同一张。"""
    b, sp, clock = make()
    b.request("birthday", PRIORITY_MODULE, once=True, max_ms=60000)
    clock.adv(seconds=61)
    b.tick(clock())
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is False


def test_long_sleep_then_wake_returns_to_idle_without_resume(qapp):
    """睡着超过短暂打断窗口，被叫醒并播完醒觉后应重新随机待机素材。"""
    b, sp, clock = make()
    assert b.request("sleep", PRIORITY_AUTO, once=False) is True
    clock.adv(seconds=16)
    b.on_user_click()
    b.on_play_finished("awake")
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is False


def test_resume_window_counts_from_original_idle_departure(qapp):
    """嵌套打断不刷新计时：从最初离开待机算已超过窗口，就不能再恢复。"""
    b, sp, clock = make()
    b.on_user_click()
    clock.adv(seconds=10)
    b.on_fast_click()
    clock.adv(seconds=6)
    b.on_play_finished("angry")
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is False


def test_natural_idle_finish_picks_fresh_asset(qapp):
    b, sp, _ = make()
    b.on_play_finished("idle")
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is False


def test_starting_or_switching_idle_category_picks_fresh_asset(qapp):
    b, sp, _ = make()
    assert sp.resume_flags[-1] is False
    b.set_idle_category("think")
    assert sp.played[-1] == "think" and sp.resume_flags[-1] is False


def test_nested_interruption_restores_original_idle(qapp):
    b, sp, _ = make()
    b.on_user_click()
    b.on_fast_click()
    b.on_play_finished("angry")
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is True


def test_idle_category_changed_during_interruption_does_not_resume(qapp):
    b, sp, _ = make()
    b.on_user_click()
    b.set_idle_category("think")
    b.on_play_finished("confuse")
    assert sp.played[-1] == "think" and sp.resume_flags[-1] is False


def test_idle_category_changed_away_and_back_during_interruption_does_not_resume(qapp):
    b, sp, _ = make()
    b.on_user_click()
    b.set_idle_category("think")
    b.set_idle_category("idle")
    b.on_play_finished("confuse")
    assert b.state == "IDLE"
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is False


def test_sleep_wake_through_awake_still_resumes_idle(qapp):
    b, sp, _ = make()
    assert b.request("sleep", PRIORITY_AUTO, once=False) is True
    assert b.state == "SLEEP"
    b.on_user_click()
    assert b.state == "AWAKE" and sp.played[-1] == "awake"
    b.on_play_finished("awake")
    assert b.state == "IDLE"
    assert sp.played[-1] == "idle" and sp.resume_flags[-1] is True


def test_same_name_idle_interruption_is_fresh_and_then_resumes(qapp):
    """整点报时等同名待机打断：报时自身随机且不记素材，超时回待机仍恢复并更新记忆。"""
    b, sp, clock = make()
    assert b.request("idle", PRIORITY_MODULE, once=True, max_ms=6000) is True
    assert sp.played == ["idle", "idle"]
    assert sp.resume_flags == [False, False]
    assert sp.remember_flags == [True, False]

    clock.adv(seconds=7)
    b.tick(clock())
    assert b.state == "IDLE"
    assert sp.played == ["idle", "idle", "idle"]
    assert sp.resume_flags == [False, False, True]
    assert sp.remember_flags == [True, False, True]


def test_same_name_idle_reminder_during_click_does_not_overwrite_original_idle(qapp):
    """点击打断期间再被同名 idle 模块请求覆盖：提醒自身不记，回待机仍恢复最初待机。"""
    b, sp, clock = make()
    b.on_user_click()
    assert b.request("idle", PRIORITY_MODULE, once=True, max_ms=6000) is True
    assert sp.played[-1] == "idle"
    assert sp.resume_flags[-1] is False and sp.remember_flags[-1] is False

    clock.adv(seconds=7)
    b.tick(clock())
    assert b.state == "IDLE"
    assert sp.played[-1] == "idle"
    assert sp.resume_flags[-1] is True and sp.remember_flags[-1] is True


def test_same_name_custom_idle_category_interruption_is_fresh_and_then_resumes(qapp):
    """通用的同名待机分类打断（如 think）同样不记提醒素材，结束后恢复原待机素材。"""
    b, sp, clock = make()
    b.set_idle_category("think")
    assert b.request("think", PRIORITY_MODULE, once=True, max_ms=6000) is True
    assert sp.played[-1] == "think"
    assert sp.resume_flags[-1] is False and sp.remember_flags[-1] is False

    clock.adv(seconds=7)
    b.tick(clock())
    assert sp.played[-1] == "think"
    assert sp.resume_flags[-1] is True and sp.remember_flags[-1] is True


# ------------------------------------------------------------ 待机自动横穿与配置


def test_idle_move_after_180_seconds_to_left_is_sustained(qapp):
    """待机满 180 秒自动横穿对应方向；素材只播一次也不代表走到边缘。"""
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    clock.adv(seconds=179)
    b.tick(clock())
    assert b.state == "IDLE" and "move-left" not in sp.played

    clock.adv(seconds=1)
    b.tick(clock())
    assert b.state == "MOVE_LEFT" and sp.played[-1] == "move-left"
    assert b._state_until is None  # 持续状态，靠走到边缘后回调结束
    b.on_play_finished("move-left")
    assert b.state == "MOVE_LEFT"
    b.on_idle_move_finished()
    assert b.state == "IDLE" and sp.played[-1] == "idle"


def test_idle_move_uses_right_direction_and_configured_interval(qapp):
    cfg = copy.deepcopy(DEFAULTS)
    cfg["pet"]["state_intervals"]["idle_to_move"] = 7
    b, sp, clock = make(cfg, direction="right")
    b.force_wander_chance(1.0)
    clock.adv(seconds=6)
    b.tick(clock())
    assert b.state == "IDLE"
    clock.adv(seconds=1)
    b.tick(clock())
    assert b.state == "MOVE_RIGHT" and sp.played[-1] == "move-right"


def test_zero_idle_move_chance_rolls_once_per_interval_not_every_tick(qapp):
    cfg = copy.deepcopy(DEFAULTS)
    cfg["pet"]["idle_move_chance"] = 0.0
    calls = []

    def direction():
        calls.append(True)
        return "left"

    b, sp, clock = make(cfg, direction=direction)
    clock.adv(seconds=180)
    for _ in range(10):
        b.tick(clock())
    assert len(calls) == 1  # 这一轮没掷中，下一个整周期再掷
    assert b.state == "IDLE" and "move-left" not in sp.played

    clock.adv(seconds=180)
    b.tick(clock())
    assert len(calls) == 2


def test_user_click_restarts_idle_move_countdown(qapp):
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    clock.adv(seconds=120)
    b.on_user_click()
    clock.adv(seconds=60)
    b.on_play_finished("confuse")  # 此时回待机，重新计满 180 秒
    clock.adv(seconds=179)
    b.tick(clock())
    assert b.state == "IDLE"
    clock.adv(seconds=1)
    b.tick(clock())
    assert b.state == "MOVE_LEFT"


def test_auto_move_only_runs_in_plain_idle_not_work_modes(qapp):
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    b.set_idle_category("think")
    clock.adv(seconds=180)
    b.tick(clock())
    assert b.state == "THINK" and "move-left" not in sp.played


def test_sleep_takes_priority_at_the_same_1800_second_boundary(qapp):
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_sleep"])
    b.tick(clock())
    assert b.state == "SLEEP" and sp.played[-1] == "sleep"
    assert "move-left" not in sp.played


def test_configured_sleep_interval_still_works_with_auto_move(qapp):
    cfg = copy.deepcopy(DEFAULTS)
    cfg["pet"]["state_intervals"]["idle_to_sleep"] = 42
    b, sp, clock = make(cfg, direction="right")
    b.force_wander_chance(1.0)
    clock.adv(seconds=41)
    b.tick(clock())
    assert b.state == "IDLE"
    clock.adv(seconds=1)
    b.tick(clock())
    assert b.state == "SLEEP"


def test_auto_move_without_a_direction_does_not_retry_every_tick(qapp):
    calls = []

    def direction():
        calls.append(True)
        return None

    b, sp, clock = make(direction=direction)
    b.force_wander_chance(1.0)
    clock.adv(seconds=180)
    for _ in range(10):
        b.tick(clock())
    assert len(calls) == 1 and b.state == "IDLE"
    assert "move-left" not in sp.played and "move-right" not in sp.played
    clock.adv(seconds=180)
    b.tick(clock())
    assert len(calls) == 2


def test_missing_direction_asset_does_not_retry_every_tick(qapp):
    class NoMoveSprite(FakeSprite):
        def play(self, category, *, resume=False, remember=True):
            self.played.append(category)
            self.resume_flags.append(resume)
            self.remember_flags.append(remember)
            return category != "move-left"

    b, sp, clock = make(sprite=NoMoveSprite(), direction="left")
    b.force_wander_chance(1.0)
    clock.adv(seconds=180)
    for _ in range(10):
        b.tick(clock())
    assert sp.played.count("move-left") == 1 and b.state == "IDLE"
    clock.adv(seconds=180)
    b.tick(clock())
    assert sp.played.count("move-left") == 2


def test_stale_idle_move_finished_ignored_after_other_state_took_over(qapp):
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    clock.adv(seconds=180)
    b.tick(clock())
    assert b.state == "MOVE_LEFT"
    b.request("eat", PRIORITY_MODULE)
    b.on_idle_move_finished()
    assert b.state == "EAT"


def test_auto_move_does_not_reset_user_inactivity_or_delay_sleep(qapp):
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    original_activity = b._last_user_activity
    clock.adv(seconds=180)
    b.tick(clock())
    assert b.state == "MOVE_LEFT"
    assert b._last_user_activity == original_activity
    b.on_idle_move_finished()
    clock.adv(seconds=1620)
    b.tick(clock())
    assert b.state == "SLEEP"


def test_due_sleep_interrupts_a_move_that_is_still_in_progress(qapp):
    """横穿跨过 1800 秒那一刻也要直接入睡，不能等走到边缘。"""
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    clock.adv(seconds=180)
    b.tick(clock())
    assert b.state == "MOVE_LEFT"
    clock.adv(seconds=1620)
    b.tick(clock())
    assert b.state == "SLEEP" and sp.played[-1] == "sleep"


def test_finished_idle_move_does_not_push_back_the_auto_walk_timer(qapp):
    """每 180 秒横穿一次不能不断重置小动作计时，否则随机走动永远轮不到。"""
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    walk_at = clock() + timedelta(seconds=2)
    b._next_auto_at = walk_at
    clock.adv(seconds=180)
    b.tick(clock())
    assert b.state == "MOVE_LEFT"
    b.on_idle_move_finished()
    assert b._next_auto_at == walk_at

    clock.adv(seconds=2)
    b.tick(clock())
    assert b.state == "WANDER"


def test_low_vital_idle_is_sustained_without_repeat_requests(qapp):
    """数值低时是待机状态本身，不能按一次性表情几秒后自动消失。"""
    for category in ("unhappy-idle", "tired-idle", "hungry-idle"):
        b, sp, clock = make()
        b.force_wander_chance(1.0)
        b.set_idle_category(category)
        assert b.state == category.upper()
        assert b.is_idling is True
        played_before = sp.played.count(category)

        for _ in range(5):
            clock.adv(seconds=10)
            b.tick(clock())
            assert b.state == category.upper()
            assert b.is_idling is True

        assert sp.played.count(category) == played_before
        assert "walk" not in sp.played


def test_low_vital_idle_suppresses_walks_but_can_still_sleep(qapp):
    cfg = copy.deepcopy(DEFAULTS)
    cfg["pet"]["state_intervals"]["idle_to_wander"] = [1, 2]
    b, sp, clock = make(cfg, direction="left")
    b.force_wander_chance(1.0)
    b.set_idle_category("hungry-idle")

    clock.adv(seconds=5)
    b.tick(clock())
    assert b.state == "HUNGRY-IDLE" and "walk" not in sp.played
    assert b.is_idling is True

    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_sleep"] - 5)
    b.tick(clock())
    assert b.state == "SLEEP" and sp.played[-1] == "sleep"
    assert b.is_idling is False


def test_low_vital_idle_skips_auto_move_but_keeps_its_category(qapp):
    b, sp, clock = make(direction="left")
    b.force_wander_chance(1.0)
    b.set_idle_category("tired-idle")
    clock.adv(seconds=DEFAULTS["pet"]["state_intervals"]["idle_to_move"] + 1)
    b.tick(clock())
    assert b.state == "TIRED-IDLE"
    assert "move-left" not in sp.played
    assert b._idle_category == "tired-idle"


def test_low_vital_idle_resumes_after_a_short_interruption(qapp):
    b, sp, clock = make()
    b.set_idle_category("hungry-idle")
    b.request("confuse", PRIORITY_USER)
    assert b.is_idling is False

    clock.adv(seconds=3)
    b.on_play_finished("confuse")
    assert b.state == "HUNGRY-IDLE" and b.is_idling is True


def test_focus_and_work_idle_modes_are_not_plain_idling(qapp):
    for category in ("think", "work", "bricklay"):
        b, _sp, _clock = make()
        b.set_idle_category(category)
        assert b.state == category.upper()
        assert b.is_idling is False
