"""整体冒烟：`PetApp` 能在离屏环境下正常启动、驱动模块、退出，且不留残留。"""

from datetime import datetime, timedelta
from pathlib import Path

import copy

from PIL import Image
import pytest
from PyQt5.QtCore import QPoint, QTimer
from PyQt5.QtWidgets import QApplication

import main as pet_main
from main import PetApp
from pet.behavior import MOVE_LEFT, PRIORITY_AUTO, PRIORITY_MODULE, STROLL, WANDER
from pet.catalog import default_categories, load_categories, save_categories
from pet.config import DEFAULTS, load_config, save_config
from pet.stroll import STROLL_SPEED_PX
from pet.wander import WALK_SPEED_PX
from ui.toast import ANCHOR_GAP


@pytest.fixture(autouse=True)
def _default_non_birthday_date(monkeypatch):
    """默认把宿主日期冻结在非生日日期，避免测试依赖运行当天。"""
    _freeze_start_date(monkeypatch, 10, 20)


def build_root(tmp_path: Path) -> Path:
    (tmp_path / "assets" / "processed").mkdir(parents=True)
    for i in range(1, 4):
        Image.new("RGB", (200, 200), (30 * i, 130, 210)).save(
            tmp_path / "assets" / "processed" / f"lulu_{i:03d}.gif"
        )
    data = default_categories()
    data["categories"]["idle"]["files"] = ["lulu_001.gif", "lulu_002.gif"]
    data["categories"]["happy"]["files"] = ["lulu_003.gif"]
    data["categories"]["walk"]["files"] = ["lulu_001.gif"]
    data["categories"]["stroll"]["files"] = ["lulu_002.gif"]
    save_categories(tmp_path / "assets" / "categories.json", data)
    save_config(tmp_path / "config.json", DEFAULTS)
    return tmp_path


def test_app_starts_and_quits_cleanly(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    QTimer.singleShot(300, app.shutdown)
    assert app.run() == 0


def test_app_starts_without_assets(qapp, tmp_path):
    """空素材目录也必须能启动（显示占位图，不崩）"""
    (tmp_path / "assets" / "processed").mkdir(parents=True)
    save_config(tmp_path / "config.json", DEFAULTS)
    app = PetApp(root=tmp_path)
    QTimer.singleShot(200, app.shutdown)
    assert app.run() == 0


def test_session_lock_sleeps_when_idle_after_three_minutes_and_unlock_keeps_sleeping(
    qapp, tmp_path, monkeypatch
):
    """真实宿主接线：待机时锁屏满 3 分钟才入睡，解锁不自动叫醒。"""
    root = build_root(tmp_path)
    data = load_categories(root / "assets" / "categories.json")
    data["categories"]["sleep"]["files"] = ["lulu_001.gif"]
    data["categories"]["awake"]["files"] = ["lulu_002.gif"]
    save_categories(root / "assets" / "categories.json", data)
    locked = [False]
    monkeypatch.setattr(pet_main, "is_session_locked", lambda: locked[0])
    app = PetApp(root=root)
    try:
        app.behavior.tick(datetime.now() + timedelta(seconds=9))  # 开场动画收尾
        assert app.behavior.state == "IDLE"
        now = [app.clock()]
        app.clock = lambda: now[0]

        app._on_lock_sleep_tick()
        assert app.behavior.state == "IDLE"

        locked[0] = True
        app._on_lock_sleep_tick()
        now[0] += timedelta(seconds=179)
        app._on_lock_sleep_tick()
        assert app.behavior.state == "IDLE"

        now[0] += timedelta(seconds=1)
        app._on_lock_sleep_tick()
        assert app.behavior.state == "SLEEP"
        assert app.modules["vitals"]._sleeping is True

        now[0] += timedelta(seconds=1)
        app._on_lock_sleep_tick()
        assert app.behavior.state == "SLEEP"

        locked[0] = False
        app._on_lock_sleep_tick()
        assert app.behavior.state == "SLEEP"
        assert app.modules["vitals"]._sleeping is True

        # 手动叫醒仍然有效，只是解锁不再替用户点这一下。
        app.behavior.wake()
        assert app.behavior.state == "AWAKE"
        assert app.modules["vitals"]._sleeping is False
    finally:
        app.shutdown()


def test_lock_sleep_checks_every_minute_on_its_own_timer(qapp, tmp_path, monkeypatch):
    """锁屏检测独立每分钟一次，不再挂在每秒的模块定时器上。"""
    calls = []
    monkeypatch.setattr(
        pet_main, "is_session_locked", lambda: calls.append(True) or False
    )
    app = PetApp(root=build_root(tmp_path))
    try:
        timer = app._lock_sleep_timer
        assert timer.isActive() is True
        assert timer.interval() == 60_000

        app._on_module_tick()
        assert calls == []

        timer.timeout.emit()
        assert calls == [True]
    finally:
        app.shutdown()
    assert timer.isActive() is False


def test_session_lock_does_not_interrupt_work(qapp, tmp_path, monkeypatch):
    """上班不是待机状态：锁屏再久也不能把正在打工的噜噜哄睡。"""
    locked = [False]
    monkeypatch.setattr(pet_main, "is_session_locked", lambda: locked[0])
    app = PetApp(root=build_root(tmp_path))
    try:
        app.behavior.tick(datetime.now() + timedelta(seconds=9))  # 开场动画收尾
        app._toggle_work(True)
        assert app.behavior.state == "WORK"

        now = app.clock()
        app.clock = lambda: now
        app._on_lock_sleep_tick()
        locked[0] = True
        app._on_lock_sleep_tick()
        app.clock = lambda: now + timedelta(seconds=180)
        app._on_lock_sleep_tick()

        assert app.behavior.state == "WORK"
        assert app.modules["economy"].working is True
        assert app.modules["vitals"]._sleeping is False
    finally:
        app.shutdown()


def test_session_lock_does_not_change_already_sleeping_pet(
    qapp, tmp_path, monkeypatch
):
    """已经睡着（或正在哄睡）的噜噜不归锁屏管，解锁也不改变它的状态。"""
    locked = [False]
    monkeypatch.setattr(pet_main, "is_session_locked", lambda: locked[0])
    app = PetApp(root=build_root(tmp_path))
    try:
        app.behavior.tick(datetime.now() + timedelta(seconds=9))  # 开场动画收尾
        assert app.behavior.request("sleep", PRIORITY_MODULE, once=False) is True
        assert app.behavior.state == "SLEEP"

        now = app.clock()
        app.clock = lambda: now
        app._on_lock_sleep_tick()
        locked[0] = True
        app._on_lock_sleep_tick()
        app.clock = lambda: now + timedelta(seconds=180)
        app._on_lock_sleep_tick()
        assert app.behavior.state == "SLEEP"

        locked[0] = False
        app._on_lock_sleep_tick()
        assert app.behavior.state == "SLEEP"
        assert app.modules["vitals"]._sleeping is True
    finally:
        app.shutdown()


def test_shutdown_is_reentrant(qapp, tmp_path):
    """重复调用 `shutdown()` 不报错（`_quit()` 会先关托盘再关应用）。"""
    app = PetApp(root=build_root(tmp_path))
    app.shutdown()
    app.shutdown()


def test_all_modules_can_be_toggled_without_error(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    for module in app.modules.values():
        module.set_enabled(True)
        module.tick(app.clock())
        module.set_enabled(False)
    assert all(not module.enabled for module in app.modules.values())
    app.shutdown()


def test_passthrough_and_edge_hide_survive_toggle(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    app.sprite.set_passthrough(True)
    app.sprite.set_passthrough(False)
    geo = QApplication.primaryScreen().geometry()
    assert app.edge_hider.maybe_hide((geo.x() + 4, 400)) is False
    assert app.edge_hider.is_hidden is False
    assert app.edge_hider.maybe_hide((geo.x(), 400)) is True
    assert app.edge_hider.is_hidden is True
    # 鼠标划过桔子不再自动弹出；把桔子拖离边缘松手才恢复显示
    centre = (geo.x() + geo.width() // 2 - app.sprite.width() // 2, geo.y() + geo.height() // 2)
    assert app.edge_hider.maybe_hide(centre) is False
    assert app.edge_hider.is_hidden is False
    app.shutdown()


def test_toast_follows_pet_while_dragging(qapp, tmp_path):
    """拖拽噜噜时气泡要跟着一起走（气泡是独立顶层窗，不会自己跟随）。"""
    app = PetApp(root=build_root(tmp_path))
    app._show_toast("跟着走")
    assert app.toast.isVisible() is True
    before = app.toast.pos()

    geo = QApplication.primaryScreen().geometry()
    app._on_drag_moved(QPoint(geo.x() + 200, geo.y() + 200))

    anchor = app._pet_anchor()
    assert app.toast.pos() != before
    assert app.toast.x() + app.toast.width() // 2 == anchor[0]
    assert app.toast.y() + app.toast.height() + ANCHOR_GAP == anchor[1]
    app.shutdown()


def test_toast_follows_pet_while_walking(qapp, tmp_path):
    """噜噜自己走动时气泡也要跟着走。"""
    app = PetApp(root=build_root(tmp_path))
    app._show_toast("走着")
    before = app.toast.pos()
    x_before = app.sprite.x()

    assert app.behavior.request("walk", PRIORITY_AUTO) is True
    assert app.behavior.state == WANDER
    app._on_tick()

    assert app.sprite.x() == x_before + WALK_SPEED_PX  # 噜噜自己挪了一格
    assert app.toast.pos() != before                   # 气泡跟着挪
    app.shutdown()


def test_stroll_from_menu_walks_along_work_area_edge(qapp, tmp_path):
    """搞搞震 ▸ 散步：先从菜单入口瞬移到工作区右下角（让开任务栏）再沿右边向上走。"""
    app = PetApp(root=build_root(tmp_path))
    area = QApplication.primaryScreen().availableGeometry()
    app._menu_handlers()["stroll"]()

    assert app.behavior.state == STROLL
    assert app.stroller.active is True
    assert app.sprite.x() == area.x() + area.width() - app.sprite.width()
    assert app.sprite.y() == area.y() + area.height() - app.sprite.height()

    app._on_tick()  # 走一帧：沿工作区右边向上
    assert app.sprite.x() == area.x() + area.width() - app.sprite.width()
    assert app.sprite.y() == area.y() + area.height() - app.sprite.height() - STROLL_SPEED_PX
    app.shutdown()


def test_idle_move_walks_to_work_area_edge_and_restores_orientation(qapp, tmp_path):
    """真实应用接线：到点横穿到工作区左缘，越走越拢，全程不镜像并回到待机。"""
    root = build_root(tmp_path)
    data = load_categories(root / "assets" / "categories.json")
    for category in ("move-left", "move-right"):
        data["categories"][category]["files"] = ["lulu_001.gif"]
    save_categories(root / "assets" / "categories.json", data)

    app = PetApp(root=root)
    try:
        app.behavior._to_idle()
        area = QApplication.primaryScreen().availableGeometry()
        start_x = area.x() + area.width() // 2 + 100
        start_y = area.y() + 80
        app.sprite.move_to(start_x, start_y)
        app.behavior.force_wander_chance(1.0)
        # 本文件的自动日期夹具会把 PetApp 心跳看到的日期固定在 2025 年。
        app.behavior._idle_move_due = pet_main.datetime.now() - timedelta(seconds=1)

        app._on_tick()
        assert app.behavior.state == MOVE_LEFT
        assert app.idle_mover.active is True
        assert app.sprite._flipped is False
        assert app.sprite.x() < start_x and app.sprite.y() == start_y

        for _ in range(1000):
            app._on_tick()
            if app.behavior.state == "IDLE":
                break
        assert app.behavior.state == "IDLE"
        assert app.idle_mover.active is False
        assert app.sprite.x() == area.x() and app.sprite.y() == start_y
        assert app.sprite._flipped is False
    finally:
        app.shutdown()


def test_leaving_edge_hide_plays_showup_again(qapp, tmp_path):
    """从贴边隐藏里露面时再播一次 `showup`；缩回桔子条不算露面。"""
    app = PetApp(root=build_root(tmp_path))
    calls = []
    app.behavior.play_showup = lambda: calls.append(True) or True

    geo = QApplication.primaryScreen().geometry()
    app.edge_hider.maybe_hide((geo.x(), 400))
    assert calls == []

    centre = (geo.x() + geo.width() // 2, geo.y() + geo.height() // 2)
    app.edge_hider.maybe_hide(centre)
    assert calls == [True]
    app.shutdown()


def test_pomodoro_focus_switches_the_idle_asset_to_think(qapp, tmp_path, monkeypatch):
    """番茄钟专注期间待机素材换成 `think`，退出专注再换回 `idle`。"""
    _freeze_start_date(monkeypatch, 10, 20)
    app = PetApp(root=build_root(tmp_path))
    app.behavior.tick(datetime.now() + timedelta(seconds=9))  # 让启动时的 `showup` 收尾
    assert app.behavior.state == "IDLE"

    pomodoro = app.modules["pomodoro"]
    assert pomodoro.enabled is False
    app._pomodoro("toggle")  # 未单独启用时，右键菜单的番茄钟操作也应直接开始
    assert pomodoro.enabled is True

    app._on_module_tick()
    assert app.behavior.state == "THINK"

    app._pomodoro("reset")
    app._on_module_tick()
    assert app.behavior.state == "IDLE"
    app.shutdown()


def _birthday_root(
    tmp_path: Path, *, with_showup: bool = True, category: str = "birthday"
) -> Path:
    root = build_root(tmp_path)
    data = load_categories(root / "assets" / "categories.json")
    data["categories"][category]["files"] = ["lulu_002.gif"]
    if with_showup:
        data["categories"]["showup"]["files"] = ["lulu_003.gif"]
        data["loops"]["lulu_003.gif"] = False
    else:
        # 连开场动画的回退素材也没有，`Sprite.play("showup")` 会直接失败。
        data["categories"]["idle"]["files"] = []
    save_categories(root / "assets" / "categories.json", data)
    return root


def _freeze_start_date(monkeypatch, month: int, day: int) -> None:
    """冻结宿主启动时看到的日期；Behavior 的时钟仍由测试显式推进。"""
    # 放到过去，避免数值模块把测试推进的“未来时间”当成在线时长而扣数值、弹通知。
    fixed = datetime(2025, month, day, 9, 0, 0)

    class _FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fixed

    monkeypatch.setattr(pet_main, "datetime", _FixedDateTime)


def test_dec_24_birthday_plays_once_after_showup_then_returns_to_idle(
    qapp, tmp_path, monkeypatch
):
    """12 月 24 日启动：开场动画后播 1 分钟生日素材，再回 idle，不替换待机。"""
    _freeze_start_date(monkeypatch, 12, 24)
    app = PetApp(root=_birthday_root(tmp_path))
    try:
        assert app.toast.isVisible() is False  # 启动不再弹文字祝福
        assert app.behavior.state == "SHOWUP"
        assert app.behavior._idle_category == "idle"

        app.sprite.play_finished.emit("showup")  # 开场动画播完
        assert app.behavior.state == "BIRTHDAY"
        assert app.sprite._current_category == "birthday"
        assert app._idle_category == "idle" and app.behavior._idle_category == "idle"

        until = app.behavior._state_until
        assert until is not None
        remaining = until - app.behavior._clock()
        assert timedelta(seconds=59) < remaining <= timedelta(seconds=60)
        app.behavior.tick(until - timedelta(milliseconds=100))
        assert app.behavior.state == "BIRTHDAY"
        app.behavior.tick(until)
        assert app.behavior.state == "IDLE"
        assert app.sprite._current_category == "idle"

        # 仍是 12 月 24 日，但节目结束后待机保持 idle；之后再次 showup 也不重播。
        app._on_module_tick()
        assert app.behavior.state == "IDLE"
        app._play_showup()
        app.sprite.play_finished.emit("showup")
        assert app.behavior.state == "IDLE"
    finally:
        app.shutdown()


def test_dec_24_birthday_starts_when_showup_cannot_play(
    qapp, tmp_path, monkeypatch
):
    """开场动画连回退素材都没有时，12 月 24 日启动直接接生日素材。"""
    _freeze_start_date(monkeypatch, 12, 24)
    app = PetApp(root=_birthday_root(tmp_path, with_showup=False))
    try:
        assert app.behavior.state == "BIRTHDAY"
        assert app.sprite._current_category == "birthday"
        assert app._idle_category == "idle"
    finally:
        app.shutdown()


def test_birthday_start_sequence_is_limited_to_dec_24(qapp, tmp_path, monkeypatch):
    """只有 12 月 24 日启动才播生日素材；相邻两天按各自原有节目收尾。"""
    for month, day in ((12, 23), (12, 25)):
        _freeze_start_date(monkeypatch, month, day)
        app = PetApp(root=_birthday_root(tmp_path / f"{month:02d}{day:02d}"))
        try:
            assert app.behavior.state == "SHOWUP"
            app.sprite.play_finished.emit("showup")
            assert app.behavior.state == ("IDLE" if day == 23 else "CHRISTMAS")
            assert app._idle_category == "idle"
            app._on_module_tick()
            assert app.behavior.state == ("IDLE" if day == 23 else "CHRISTMAS")
        finally:
            app.shutdown()


def test_dec_25_christmas_plays_once_after_showup_then_returns_to_idle(
    qapp, tmp_path, monkeypatch
):
    """12 月 25 日启动：开场动画后播 1 分钟圣诞素材，再回 idle。"""
    _freeze_start_date(monkeypatch, 12, 25)
    app = PetApp(root=_birthday_root(tmp_path, category="christmas"))
    try:
        assert app.behavior.state == "SHOWUP"
        app.sprite.play_finished.emit("showup")
        assert app.behavior.state == "CHRISTMAS"
        assert app.sprite._current_category == "christmas"

        until = app.behavior._state_until
        assert until is not None
        remaining = until - app.behavior._clock()
        assert timedelta(seconds=59) < remaining <= timedelta(seconds=60)
        app.behavior.tick(until)
        assert app.behavior.state == "IDLE"
        assert app.sprite._current_category == "idle"
    finally:
        app.shutdown()


def test_dec_24_birthday_sing_every_five_minutes_while_idle(
    qapp, tmp_path, monkeypatch
):
    """12 月 24 日：待机每 5 分钟判定一次，命中后唱 30 秒并冒泡 30 秒。"""
    _freeze_start_date(monkeypatch, 12, 24)
    monkeypatch.setattr(pet_main.random, "random", lambda: 0.0)
    app = PetApp(root=_birthday_root(tmp_path, category="sing"))
    now = datetime(2025, 12, 24, 9, 0, 0)
    try:
        app.sprite.play_finished.emit("showup")
        assert app.behavior.state == "BIRTHDAY"
        app.behavior.tick(app.behavior._state_until)
        assert app.behavior.state == "IDLE"

        app._maybe_birthday_sing(now)
        assert app._next_birthday_sing_at == now + timedelta(minutes=5)
        app._maybe_birthday_sing(now + timedelta(minutes=4, seconds=59))
        assert app.behavior.state == "IDLE"

        app._maybe_birthday_sing(now + timedelta(minutes=5))
        assert app.behavior.state == "SING"
        assert app.sprite._current_category == "sing"
        assert app.toast.isVisible() is True
        assert app.toast.current_text == "Happy Birthday to You ~"
        assert app.toast._timer.interval() == 30_000
        until = app.behavior._state_until
        assert until is not None
        remaining = until - app.behavior._clock()
        assert timedelta(seconds=29) < remaining <= timedelta(seconds=30)
        assert app._next_birthday_sing_at == now + timedelta(minutes=10)

        app.sprite.play_finished.emit("sing")
        assert app.behavior.state == "IDLE"
        assert app.toast.isVisible() is False
        app._maybe_birthday_sing(now + timedelta(minutes=10))
        assert app.behavior.state == "SING"
    finally:
        app.shutdown()


def test_birthday_sing_rolls_fifty_percent_at_each_due_check(
    qapp, tmp_path, monkeypatch
):
    """生日唱歌每个到期点独立掷 50%；没命中不补播也不冒泡，等下一轮。"""
    _freeze_start_date(monkeypatch, 12, 24)
    app = PetApp(root=_birthday_root(tmp_path, category="sing"))
    now = datetime(2025, 12, 24, 9, 0, 0)
    try:
        app.sprite.play_finished.emit("showup")
        app.behavior.tick(app.behavior._state_until)
        assert app.behavior.state == "IDLE"
        app._maybe_birthday_sing(now)

        monkeypatch.setattr(pet_main.random, "random", lambda: 0.5)
        app._maybe_birthday_sing(now + timedelta(minutes=5))
        assert app.behavior.state == "IDLE"
        assert app.toast.isVisible() is False
        assert app._next_birthday_sing_at == now + timedelta(minutes=10)

        monkeypatch.setattr(pet_main.random, "random", lambda: 0.499999)
        app._maybe_birthday_sing(now + timedelta(minutes=10))
        assert app.behavior.state == "SING"
        assert app.toast.isVisible() is True
        assert app.toast._timer.interval() == 30_000
        until = app.behavior._state_until
        assert until is not None
        remaining = until - app.behavior._clock()
        assert timedelta(seconds=29) < remaining <= timedelta(seconds=30)
        assert app._next_birthday_sing_at == now + timedelta(minutes=15)
    finally:
        app.shutdown()


def test_birthday_sing_toast_hides_when_sing_times_out(qapp, tmp_path, monkeypatch):
    """sing 到时回待机时就收起生日气泡，且不能误收之后出现的普通提醒。"""
    _freeze_start_date(monkeypatch, 12, 24)
    monkeypatch.setattr(pet_main.random, "random", lambda: 0.0)
    app = PetApp(root=_birthday_root(tmp_path, category="sing"))
    now = datetime(2025, 12, 24, 9, 0, 0)
    try:
        app.sprite.play_finished.emit("showup")
        app.behavior.tick(app.behavior._state_until)
        assert app.behavior.state == "IDLE"
        app._maybe_birthday_sing(now)
        app._maybe_birthday_sing(now + timedelta(minutes=5))
        assert app.behavior.state == "SING"
        assert app.toast.isVisible() is True

        app.behavior.tick(app.behavior._state_until)
        assert app.behavior.state == "IDLE"
        assert app.sprite._current_category != "sing"
        assert app.toast.isVisible() is False

        # 同一轮测试里再唱一次，并用普通提醒覆盖生日文字；sing 结束后普通提醒应继续显示。
        app._maybe_birthday_sing(now + timedelta(minutes=10))
        assert app.behavior.state == "SING"
        app._show_toast("该喝水啦")
        app.sprite.play_finished.emit("sing")
        assert app.behavior.state == "IDLE"
        assert app.toast.isVisible() is True
        assert app.toast.current_text == "该喝水啦"
    finally:
        app.shutdown()


def test_birthday_sing_requires_idle_state(qapp, tmp_path, monkeypatch):
    """到点时不是 idle 就不打断，等回到 idle 再唱。"""
    _freeze_start_date(monkeypatch, 12, 24)
    monkeypatch.setattr(pet_main.random, "random", lambda: 0.0)
    app = PetApp(root=_birthday_root(tmp_path, category="sing"))
    now = datetime(2025, 12, 24, 9, 0, 0)
    try:
        app.sprite.play_finished.emit("showup")
        assert app.behavior.state == "BIRTHDAY"
        app.behavior.tick(app.behavior._state_until)
        assert app.behavior.state == "IDLE"
        app._maybe_birthday_sing(now)

        assert app.behavior.request("stroll", PRIORITY_MODULE, once=False)
        app.toast.hide()
        app._maybe_birthday_sing(now + timedelta(minutes=5))
        assert app.behavior.state == "STROLL"
        assert app.toast.isVisible() is False

        app.behavior.on_stroll_finished()
        assert app.behavior.state == "IDLE"
        app._maybe_birthday_sing(now + timedelta(minutes=5))
        assert app.behavior.state == "SING"
        assert app.toast.current_text == "Happy Birthday to You ~"
    finally:
        app.shutdown()


def test_birthday_sing_is_limited_to_dec_24(qapp, tmp_path, monkeypatch):
    """只有 12 月 24 日才触发生日唱歌。"""
    for month, day in ((12, 23), (12, 25)):
        _freeze_start_date(monkeypatch, month, day)
        app = PetApp(root=_birthday_root(tmp_path / f"{month:02d}{day:02d}", category="sing"))
        now = datetime(2025, month, day, 9, 0, 0)
        try:
            app.sprite.play_finished.emit("showup")
            app._maybe_birthday_sing(now)
            app._maybe_birthday_sing(now + timedelta(minutes=5))
            assert app.behavior.state == ("IDLE" if day == 23 else "CHRISTMAS")
            assert app.toast.isVisible() is False
        finally:
            app.shutdown()


def test_double_click_does_not_open_settings(qapp, tmp_path, monkeypatch):
    """双击噜噜不再弹设置面板，设置只从右键菜单进。"""

    opened = []

    class _FakeSignal:
        def connect(self, *args):
            pass

    class _FakeDialog:
        def __init__(self, *args, **kwargs):
            opened.append(True)
            self.config_saved = _FakeSignal()

        def exec_(self):
            return 0

    app = PetApp(root=build_root(tmp_path))
    monkeypatch.setattr(pet_main, "SettingsDialog", _FakeDialog)

    app.sprite.double_clicked.emit()
    assert opened == []

    app._menu_handlers()["open_settings"]()  # 右键菜单的入口仍在
    assert opened == [True]
    app.shutdown()


def test_click_and_fast_click_do_not_toast(qapp, tmp_path):
    """点击 / 连点只让噜噜做反应，不再冒泡；气泡只留给模块的到点提醒。"""
    app = PetApp(root=build_root(tmp_path))
    app.sprite.clicked.emit()
    app.sprite.fast_clicked.emit()
    assert app.toast.isVisible() is False
    app.shutdown()


def test_click_interruption_resumes_the_same_idle_movie(qapp, tmp_path, monkeypatch):
    """真实点击打断待机后，回待机应恢复点击前那张素材，而不是重新换一张。"""
    app = PetApp(root=build_root(tmp_path))
    try:
        # 启动时先播 `showup`（无专属素材会回退到 `idle`），先让开场收尾回到真正的待机。
        app.behavior.tick(datetime.now() + timedelta(seconds=9))
        assert app.behavior.state == "IDLE"
        original = Path(app.sprite.current_movie().fileName()).name
        assert original in {"lulu_001.gif", "lulu_002.gif"}
        other = "lulu_002.gif" if original == "lulu_001.gif" else "lulu_001.gif"

        def fake_pick(data, category, processed_dir, track=None, rng=None, preferred=None):
            return processed_dir / (preferred or other)

        monkeypatch.setattr("pet.sprite.pick", fake_pick)
        app.sprite.clicked.emit()
        assert Path(app.sprite.current_movie().fileName()).name == other
        app.behavior.on_play_finished("confuse")
        assert app.behavior.state == "IDLE"
        assert Path(app.sprite.current_movie().fileName()).name == original
    finally:
        app.shutdown()


def test_long_interruption_returns_to_a_fresh_idle_movie(qapp, tmp_path, monkeypatch):
    """真实待机经过超窗长打断后，应重新随机到另一张，而不是恢复最初的素材。"""
    app = PetApp(root=build_root(tmp_path))
    try:
        clock = [datetime.now()]
        app.behavior._clock = lambda: clock[0]
        app.behavior.tick(clock[0] + timedelta(seconds=9))
        assert app.behavior.state == "IDLE"
        original = Path(app.sprite.current_movie().fileName()).name
        assert original in {"lulu_001.gif", "lulu_002.gif"}
        other = "lulu_002.gif" if original == "lulu_001.gif" else "lulu_001.gif"

        def fake_pick(data, category, processed_dir, track=None, rng=None, preferred=None):
            return processed_dir / (preferred or other)

        monkeypatch.setattr("pet.sprite.pick", fake_pick)
        assert app.behavior.request("birthday", PRIORITY_MODULE, once=True, max_ms=60000)
        clock[0] += timedelta(seconds=62)
        app.behavior.tick(clock[0])
        assert app.behavior.state == "IDLE"
        assert Path(app.sprite.current_movie().fileName()).name == other
    finally:
        app.shutdown()


def test_module_notify_still_toasts(qapp, tmp_path):
    """保留的那条路径：模块到点提醒照旧冒泡。"""
    app = PetApp(root=build_root(tmp_path))
    app._module_notify("该喝水啦", "drink")
    assert app.toast.isVisible() is True
    assert app.toast.current_text == "该喝水啦"
    app.shutdown()


# ---------------------------------------------------------------- 生活系统接线


def test_life_actions_do_not_show_toasts(qapp, tmp_path, monkeypatch):
    """上下班、搬砖、入睡与喂食保留动作和数值变化，但不再弹文字气泡。"""
    root = build_root(tmp_path)
    cfg = load_config(root / "config.json")
    cfg["modules"]["economy"]["coins"] = 100
    cfg["modules"]["vitals"].update({"mood": 50, "satiety": 50})
    save_config(root / "config.json", cfg)
    app = PetApp(root=root)
    shown = []
    monkeypatch.setattr(app.toast, "show_message", lambda text, *a, **kw: shown.append(text))
    handlers = app._menu_handlers()

    handlers["soothe"]()
    assert app.behavior.state == "SLEEP_PENDING"
    handlers["soothe"]()
    handlers["toggle_work"](True)
    handlers["toggle_work"](False)
    handlers["toggle_bricklay"](True)
    handlers["toggle_bricklay"](False)
    handlers["buy_food"]("hamburger")

    assert shown == []
    assert app.modules["economy"].coins == 70
    assert app.modules["vitals"].satiety == 80
    app.shutdown()


def test_buy_food_without_coins_does_not_show_toast(qapp, tmp_path, monkeypatch):
    app = PetApp(root=build_root(tmp_path))
    shown = []
    monkeypatch.setattr(app.toast, "show_message", lambda text, *a, **kw: shown.append(text))

    app._menu_handlers()["buy_food"]("watermelon")

    assert shown == []
    app.shutdown()


def test_low_vitals_keep_sustained_idle_without_toast_and_recover(
    qapp, tmp_path, monkeypatch
):
    root = build_root(tmp_path)
    cfg = load_config(root / "config.json")
    cfg["modules"]["vitals"]["mood"] = 9
    save_config(root / "config.json", cfg)
    app = PetApp(root=root)
    shown = []
    monkeypatch.setattr(app.toast, "show_message", lambda text, *a, **kw: shown.append(text))
    try:
        vitals = app.modules["vitals"]
        vitals.tick(datetime.now() + timedelta(seconds=1))
        app._sync_life()
        app.behavior.tick(datetime.now() + timedelta(seconds=9))  # 开场动画收尾

        assert shown == []
        assert app.behavior.state == "UNHAPPY-IDLE"
        assert app.behavior.is_idling is True
        for seconds in (20, 40):
            app.behavior.tick(datetime.now() + timedelta(seconds=seconds))
            assert app.behavior.state == "UNHAPPY-IDLE"

        vitals.feed(satiety=0, mood=30)
        app._sync_life()
        assert app.behavior.state == "IDLE"
        assert app.behavior.is_idling is True
    finally:
        app.shutdown()


def test_low_satiety_uses_hungry_idle_category(qapp, tmp_path):
    root = build_root(tmp_path)
    data = load_categories(root / "assets" / "categories.json")
    data["categories"]["hungry-idle"]["files"] = ["lulu_003.gif"]
    save_categories(root / "assets" / "categories.json", data)
    cfg = load_config(root / "config.json")
    cfg["modules"]["vitals"]["satiety"] = 9
    save_config(root / "config.json", cfg)
    app = PetApp(root=root)
    try:
        app.modules["vitals"].tick(datetime.now() + timedelta(seconds=1))
        app._sync_life()
        app.behavior.tick(datetime.now() + timedelta(seconds=9))
        assert app.behavior._idle_category == "hungry-idle"
        assert app.behavior.state == "HUNGRY-IDLE"
    finally:
        app.shutdown()


def test_sustained_low_vital_idle_can_still_be_locked_to_sleep(
    qapp, tmp_path, monkeypatch
):
    root = build_root(tmp_path)
    data = load_categories(root / "assets" / "categories.json")
    data["categories"]["sleep"]["files"] = ["lulu_001.gif"]
    save_categories(root / "assets" / "categories.json", data)
    cfg = load_config(root / "config.json")
    cfg["modules"]["vitals"]["mood"] = 9
    save_config(root / "config.json", cfg)
    locked = [False]
    monkeypatch.setattr(pet_main, "is_session_locked", lambda: locked[0])
    app = PetApp(root=root)
    try:
        app.modules["vitals"].tick(datetime.now() + timedelta(seconds=1))
        app._sync_life()
        app.behavior.tick(datetime.now() + timedelta(seconds=9))
        assert app.behavior.state == "UNHAPPY-IDLE"

        now = [app.clock()]
        app.clock = lambda: now[0]
        locked[0] = True
        app._on_lock_sleep_tick()
        now[0] += timedelta(seconds=180)
        app._on_lock_sleep_tick()
        assert app.behavior.state == "SLEEP"
    finally:
        app.shutdown()


def test_status_line_combines_vitals_and_coins(qapp, tmp_path):
    """托盘悬停由宿主把两个模块的片段拼起来，谁也不会覆盖谁。"""
    app = PetApp(root=build_root(tmp_path))
    seen = []
    app._set_tray_text = seen.append
    app._update_status()
    assert seen == ["心情 80 · 活力 80 · 饱腹 80 · 噜噜币 0"]
    app.shutdown()


def test_buy_food_spends_coins_and_feeds_the_pet(qapp, tmp_path):
    root = build_root(tmp_path)
    cfg = load_config(root / "config.json")
    cfg["modules"]["economy"]["coins"] = 100
    cfg["modules"]["vitals"].update({"satiety": 50, "mood": 50})
    save_config(root / "config.json", cfg)

    app = PetApp(root=root)
    app._menu_handlers()["buy_food"]("hamburger")

    assert app.modules["economy"].coins == 70      # 100 - 30
    assert app.modules["vitals"].satiety == 80     # 50 + 30
    assert app.modules["vitals"].mood == 80
    app.shutdown()


def test_buy_food_without_coins_changes_nothing(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    before = app.modules["vitals"].satiety
    app._menu_handlers()["buy_food"]("watermelon")
    assert app.modules["economy"].coins == 0
    assert app.modules["vitals"].satiety == before
    app.shutdown()


def test_work_toggle_drives_economy_and_working_decay(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    handlers = app._menu_handlers()

    handlers["toggle_work"](True)
    assert app.modules["economy"].working is True
    assert app.modules["vitals"]._working is True  # 上班只加速心情衰减

    handlers["toggle_work"](False)
    assert app.modules["economy"].working is False
    assert app.modules["vitals"]._working is False
    app.shutdown()


def test_bubble_effect_respects_work_and_stops_on_drag(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    try:
        app._toggle_work(True)
        app._blow_bubble()
        assert not app.bubbles.isVisible()
        app._toggle_work(False)
        app._blow_bubble()
        assert app.bubbles.isVisible() and app.behavior.state == "BUBBLE"
        app.behavior.on_drag_started()
        assert not app.bubbles.isVisible()
    finally:
        app.shutdown()


def test_soothe_puts_the_pet_to_sleep(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    try:
        handlers = app._menu_handlers()
        handlers["soothe"]()
        assert app.behavior.state == "SLEEP_PENDING"
        assert app.modules["vitals"]._sleeping is False

        app.behavior.on_play_finished("sleep1")
        started = app.behavior._clock()
        app.behavior.tick(started + timedelta(seconds=9))
        assert app.behavior.state == "SLEEP_PENDING"
        assert app.modules["vitals"]._sleeping is False

        app.behavior.tick(started + timedelta(seconds=10))
        assert app.behavior.state == "SLEEP"
        assert app.modules["vitals"]._sleeping is True  # 正式睡着后活力才回升
    finally:
        app.shutdown()


def test_second_soothe_click_cancels_pending_sleep(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    try:
        handlers = app._menu_handlers()
        handlers["soothe"]()
        handlers["soothe"]()
        assert app.behavior.state == "IDLE"
        assert app.modules["vitals"]._sleeping is False
        assert app._activity() is None
    finally:
        app.shutdown()


def test_activity_locks_block_side_effects_and_release(qapp, tmp_path, monkeypatch):
    root = build_root(tmp_path)
    cfg = load_config(root / "config.json")
    cfg["modules"]["economy"]["coins"] = 5
    save_config(root / "config.json", cfg)
    app = PetApp(root=root)
    monkeypatch.setattr(pet_main.random, "random", lambda: 1)
    economy, vitals = app.modules["economy"], app.modules["vitals"]
    app._toggle_work(True)
    app._toggle_bricklay(True)
    app._buy_food("watermelon")
    app._soothe()
    app._listen_music()
    assert economy.working and not economy.bricklaying
    assert economy.coins == 5 and vitals.mood == 80 and not vitals._sleeping
    app._toggle_work(False)

    for start, finish in (
        (app._listen_music, lambda: app.behavior.on_play_finished("music")),
        (app._blow_bubble, lambda: app.behavior.on_play_finished("bubble")),
        (app._start_stroll, app.behavior.on_stroll_finished),
    ):
        before = vitals.mood
        start()
        app._listen_music()
        app._toggle_bricklay(True)
        assert app._activity() == "play" and not economy.earning
        assert vitals.mood == before + 5
        finish()
        assert app._activity() is None

    app._soothe()
    app._buy_food("watermelon")
    assert app._activity() == "sleep" and economy.coins == 5
    app._soothe()
    app._buy_food("watermelon")
    app._toggle_work(True)
    assert app._activity() == "food" and not economy.earning and economy.coins == 0
    app.behavior.on_play_finished("watermelon")
    app._toggle_bricklay(True)
    app._toggle_work(True)
    assert economy.bricklaying and not economy.working
    app.shutdown()


def test_apply_settings_keeps_runtime_vitals(qapp, tmp_path):
    """设置面板保存会整份覆盖配置，靠 `sync_config` 把运行时数值补回去。"""
    app = PetApp(root=build_root(tmp_path))
    stale = copy.deepcopy(app.config)  # 面板打开时的旧快照
    app.modules["vitals"].feed(satiety=10, mood=10)  # 80 → 90

    app._apply_settings(stale)

    assert app.config["modules"]["vitals"]["satiety"] == 90
    assert app.config["modules"]["vitals"]["mood"] == 90
    app.shutdown()


def test_apply_settings_syncs_autostart(qapp, tmp_path, monkeypatch):
    """设置面板保存的 autostart 要立即同步到系统启动项。"""
    calls = []
    monkeypatch.setattr(
        pet_main, "sync", lambda want, command: calls.append((want, command)) or want
    )
    app = PetApp(root=build_root(tmp_path))
    try:
        cfg = copy.deepcopy(app.config)
        cfg["autostart"] = True
        app._apply_settings(cfg)
        assert calls[-1][0] is True
        assert app.config["autostart"] is True
    finally:
        app.shutdown()


def test_apply_settings_reschedules_health_reminder_when_interval_changes(qapp, tmp_path):
    """设置面板保存新的久坐间隔后，运行中的倒计时要立即按新间隔重排。"""
    app = PetApp(root=build_root(tmp_path))
    try:
        reminder = app.modules["health_reminder"]
        now = datetime(2026, 10, 20, 9, 30)
        reminder._clock = lambda: now
        cfg = copy.deepcopy(app.config)
        cfg["modules"]["health_reminder"]["sit_min"] = 1

        app._apply_settings(cfg)

        assert reminder.next_at("sit") == now + timedelta(minutes=1)
    finally:
        app.shutdown()


# ---------------------------------------------------------------- 状态卡接线


def test_show_status_card_pops_with_live_numbers(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    app._show_status_card()
    assert app.status_card.isVisible() is True
    assert app.status_card.note_text() == "0"
    app.shutdown()


def test_show_status_card_noop_without_both_modules(qapp, tmp_path):
    """数值 / 经济模块缺一就不弹（避免画一张空卡）。"""
    app = PetApp(root=build_root(tmp_path))
    saved = app.modules
    app.modules = {"vitals": saved["vitals"]}  # 抽掉 economy
    assert app._fill_status_card() is False
    app._show_status_card()
    assert app.status_card.isVisible() is False
    app.modules = saved
    app.shutdown()


def test_status_card_refreshes_while_visible(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    app._show_status_card()
    assert app.status_card.note_text() == "0"

    app.modules["economy"]._coins = 55
    app._update_status()  # 心跳每秒都会调它
    assert app.status_card.note_text() == "55"
    app.shutdown()


def test_hiding_pet_hides_status_card(qapp, tmp_path):
    app = PetApp(root=build_root(tmp_path))
    app._show_status_card()
    app._toggle_visible()
    assert app.status_card.isVisible() is False
    app.shutdown()
