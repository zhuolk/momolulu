import os
import time
from datetime import datetime, timedelta
from pathlib import Path

from PIL import Image
from PyQt5.QtCore import QEvent, QPoint, Qt
from PyQt5.QtGui import QMouseEvent, QMovie, QPixmap

from pet.behavior import Behavior, PRIORITY_MODULE
from pet.catalog import add_unassigned, default_categories, set_enabled, set_loop
from pet.config import DEFAULTS
from pet.sprite import Sprite, placeholder_pixmap, render_frame


def make_gif(path: Path, frames=4, size=(320, 320)):
    # 每帧颜色必须不同：PIL 会把完全相同的连续帧合并，退化成单帧 GIF
    imgs = [Image.new("RGB", size, (20 * i, 20 * i, 20 * i)) for i in range(frames)]
    imgs[0].save(path, save_all=True, append_images=imgs[1:], duration=100, loop=0)


def catalog_with(tmp_path, names=("lulu_001.gif",), track="transparent", category="idle", loops=None):
    d = default_categories()
    for n in names:
        make_gif(tmp_path / n)
    d["categories"][category]["files"] = list(names)
    add_unassigned(d, list(names), {n: track for n in names})
    for name, loopable in (loops or {}).items():
        set_loop(d, name, loopable)
    return d


def press(s, pos, button=Qt.LeftButton):
    s.mousePressEvent(QMouseEvent(QEvent.MouseButtonPress, QPoint(*pos), button, button, Qt.NoModifier))


def release(s, pos, button=Qt.LeftButton):
    s.mouseReleaseEvent(QMouseEvent(QEvent.MouseButtonRelease, QPoint(*pos), button, button, Qt.NoModifier))


def move(s, pos):
    s.mouseMoveEvent(QMouseEvent(QEvent.MouseMove, QPoint(*pos), Qt.NoButton, Qt.LeftButton, Qt.NoModifier))


def test_window_flags_and_attributes(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    assert s.windowFlags() & Qt.FramelessWindowHint and s.windowFlags() & Qt.WindowStaysOnTopHint
    assert s.testAttribute(Qt.WA_TranslucentBackground) and s.testAttribute(Qt.WA_ShowWithoutActivating)


def test_play_missing_assets_returns_false_and_shows_placeholder(qapp, tmp_path):
    """Review Focus #1"""
    s = Sprite(default_categories(), tmp_path, DEFAULTS)
    assert s.play("idle") is False and s.current_frame_pixmap() is not None


def test_play_existing_asset_returns_true(qapp, tmp_path):
    assert Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS).play("idle") is True


def test_loopable_asset_repeats_forever_and_never_reports_finished(qapp, tmp_path):
    """可循环素材一直播下去，不会报「播完」（谁也不能把它变成只播一次）。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    reported = []
    s.play_finished.connect(reported.append)

    assert s.play("idle") is True
    assert s.current_movie().loopCount == -1
    s.current_movie().finished.emit()
    assert reported == []


def test_single_shot_asset_plays_once_and_reports_finished(qapp, tmp_path):
    """标了「只播一次」的素材播完最后一帧就停，并报出分类名。"""
    s = Sprite(catalog_with(tmp_path, loops={"lulu_001.gif": False}), tmp_path, DEFAULTS)
    reported = []
    s.play_finished.connect(reported.append)

    assert s.play("idle") is True
    assert s.current_movie().loopCount == 1
    s.current_movie().finished.emit()
    assert reported == ["idle"]


def test_single_shot_asset_restarts_when_played_again(qapp, tmp_path):
    """播完的只播一次素材再被请求时必须从头再播，否则画面死在末帧。"""
    s = Sprite(catalog_with(tmp_path, loops={"lulu_001.gif": False}), tmp_path, DEFAULTS)
    s.play("idle")
    s.current_movie().stop()  # 模拟播完最后一帧后 QMovie 自行停下

    assert s.play("idle") is True
    assert s.current_movie().state() == QMovie.Running


def drive_movie(qapp, seconds=0.0, until=None):
    """跑事件循环推进 GIF（QMovie 靠内部定时器走帧，必须处理事件）。"""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if until is not None and until():
            return True
        qapp.processEvents()
        time.sleep(0.005)
    return bool(until()) if until is not None else True


def test_single_shot_asset_stops_after_one_cycle(qapp, tmp_path):
    """回归：Qt 对 GIF 不认 `loopCount`（`finished` 永不发），只播一次的素材必须靠帧号兜底停下。

    测试素材 4 帧 × 100ms = 一轮约 0.4s。
    """
    s = Sprite(catalog_with(tmp_path, loops={"lulu_001.gif": False}), tmp_path, DEFAULTS)
    reported = []
    s.play_finished.connect(reported.append)

    assert s.play("idle") is True
    assert drive_movie(qapp, seconds=3.0, until=lambda: bool(reported))
    assert reported == ["idle"]
    assert s.current_movie().state() == QMovie.NotRunning


def test_loopable_asset_never_stops_by_itself(qapp, tmp_path):
    """可循环素材跑满好几轮也不会自己停下、不会报「播完」。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    reported = []
    s.play_finished.connect(reported.append)

    assert s.play("idle") is True
    drive_movie(qapp, seconds=0.6)  # 一轮 0.4s，这里跑过一轮半
    assert reported == []
    assert s.current_movie().state() == QMovie.Running


def test_playing_the_same_asset_does_not_restart_it(qapp, tmp_path):
    """同一素材重复请求不能被当成重播：循环动画会一次次跳回第一帧。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.play("idle")
    movie = s.current_movie()
    s.play("idle")
    assert s.current_movie() is movie and movie.state() == QMovie.Running


def test_resume_reuses_last_asset_of_requested_category(qapp, tmp_path, monkeypatch):
    names = ("lulu_001.gif", "lulu_002.gif")
    catalog = catalog_with(tmp_path, names=names)
    calls = []
    fresh_picks = iter(("lulu_001.gif", "lulu_002.gif"))

    def fake_pick(data, category, processed_dir, track=None, rng=None, preferred=None):
        calls.append((category, preferred))
        if preferred is not None:
            return processed_dir / preferred
        if category == "confuse":
            return processed_dir / "lulu_002.gif"
        return processed_dir / next(fresh_picks)

    monkeypatch.setattr("pet.sprite.pick", fake_pick)
    s = Sprite(catalog, tmp_path, DEFAULTS)

    assert s.play("idle") is True
    first = s.current_movie()
    assert s.play("confuse") is True       # 无 confuse 素材的调用仍走现有回退
    assert s.play("idle", resume=True) is True
    assert calls == [
        ("idle", None), ("confuse", None), ("idle", "lulu_001.gif"),
    ]
    assert s.current_movie() is first
    assert Path(first.fileName()).name == "lulu_001.gif"

    # 自然新请求重新随机，并更新该分类的记忆
    assert s.play("idle") is True
    assert calls[-1] == ("idle", None)
    assert Path(s.current_movie().fileName()).name == "lulu_002.gif"

    # 释放影片缓存后，仍按记住的文件名重新加载同一张图
    s.release_movies()
    assert s.play("idle", resume=True) is True
    assert calls[-1] == ("idle", "lulu_002.gif")
    assert Path(s.current_movie().fileName()).name == "lulu_002.gif"


def test_resume_without_memory_picks_fresh(qapp, tmp_path, monkeypatch):
    """全新的 Sprite 恢复待机时没有记忆，交给 pick 正常随机挑选。"""
    catalog = catalog_with(tmp_path)
    calls = []

    def fake_pick(data, category, processed_dir, track=None, rng=None, preferred=None):
        calls.append((category, preferred))
        return processed_dir / "lulu_001.gif"

    monkeypatch.setattr("pet.sprite.pick", fake_pick)
    s = Sprite(catalog, tmp_path, DEFAULTS)

    assert s.play("idle", resume=True) is True
    assert calls == [("idle", None)]
    assert Path(s.current_movie().fileName()).name == "lulu_001.gif"


def test_resume_restarts_same_running_movie_from_first_frame(qapp, tmp_path):
    """打断分类回退到屏幕上的同一张待机图后，恢复待机仍要从第一帧重播。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    assert s.play("idle") is True
    movie = s.current_movie()
    assert movie.jumpToFrame(1) is True
    assert movie.currentFrameNumber() == 1

    assert s.play("eat") is True  # eat 没有自有素材，回退到当前待机的同一文件
    assert s.current_movie() is movie and movie.state() == QMovie.Running
    assert movie.currentFrameNumber() == 1

    assert s.play("idle", resume=True) is True
    assert s.current_movie() is movie
    assert movie.state() == QMovie.Running
    assert movie.currentFrameNumber() == 0


def test_resume_updates_memory_when_preferred_is_rejected(qapp, tmp_path):
    """记忆的素材被停用后，恢复改播新素材，并用新文件更新记忆。"""
    catalog = catalog_with(tmp_path, names=("lulu_001.gif", "lulu_002.gif"))
    set_enabled(catalog, "lulu_002.gif", False)
    s = Sprite(catalog, tmp_path, DEFAULTS)
    assert s.play("idle") is True
    assert Path(s.current_movie().fileName()).name == "lulu_001.gif"

    set_enabled(catalog, "lulu_001.gif", False)
    set_enabled(catalog, "lulu_002.gif", True)
    assert s.play("idle", resume=True) is True
    assert Path(s.current_movie().fileName()).name == "lulu_002.gif"

    # 重新启用旧素材后释放缓存再恢复：必须按更新后的记忆选 lulu_002
    set_enabled(catalog, "lulu_001.gif", True)
    s.release_movies()
    assert s.play("idle", resume=True) is True
    assert Path(s.current_movie().fileName()).name == "lulu_002.gif"


def test_remember_false_keeps_previous_memory_for_resume(qapp, tmp_path, monkeypatch):
    """remember=False 的播放仍正常随机，但保留该分类原有记忆供后续恢复。"""
    catalog = catalog_with(tmp_path, names=("lulu_001.gif", "lulu_002.gif"))
    calls = []

    def fake_pick(data, category, processed_dir, track=None, rng=None, preferred=None):
        calls.append((category, preferred))
        if preferred is not None:
            return processed_dir / preferred
        return processed_dir / ("lulu_001.gif" if len(calls) == 1 else "lulu_002.gif")

    monkeypatch.setattr("pet.sprite.pick", fake_pick)
    s = Sprite(catalog, tmp_path, DEFAULTS)

    assert s.play("idle") is True
    assert Path(s.current_movie().fileName()).name == "lulu_001.gif"

    # 同名请求照常随机选到 002，但这次不更新 idle 的记忆
    assert s.play("idle", remember=False) is True
    assert calls[-1] == ("idle", None)
    assert Path(s.current_movie().fileName()).name == "lulu_002.gif"

    s.release_movies()
    assert s.play("idle", resume=True) is True
    assert calls[-1] == ("idle", "lulu_001.gif")
    assert Path(s.current_movie().fileName()).name == "lulu_001.gif"


def test_same_name_idle_interruption_keeps_original_idle_movie(qapp, tmp_path, monkeypatch):
    """同名待机提醒随机播新图但不覆盖待机记忆，超时回待机仍恢复原待机图。"""
    catalog = catalog_with(tmp_path, names=("lulu_001.gif", "lulu_002.gif"))
    calls = []

    def fake_pick(data, category, processed_dir, track=None, rng=None, preferred=None):
        calls.append((category, preferred))
        if preferred is not None:
            return processed_dir / preferred
        fresh_idle_count = sum(1 for c, p in calls if c == "idle" and p is None)
        return processed_dir / ("lulu_001.gif" if fresh_idle_count == 1 else "lulu_002.gif")

    monkeypatch.setattr("pet.sprite.pick", fake_pick)
    s = Sprite(catalog, tmp_path, DEFAULTS)
    b = Behavior(s, DEFAULTS)
    b.start()
    assert Path(s.current_movie().fileName()).name == "lulu_001.gif"

    assert b.request("idle", PRIORITY_MODULE, once=True, max_ms=6000) is True
    assert Path(s.current_movie().fileName()).name == "lulu_002.gif"
    assert calls[-1] == ("idle", None)

    b.tick(datetime.now() + timedelta(seconds=7))
    assert b.state == "IDLE"
    assert Path(s.current_movie().fileName()).name == "lulu_001.gif"
    assert calls[-1] == ("idle", "lulu_001.gif")


def test_movie_cache_bounded_and_switches_assets(qapp, tmp_path):
    names = tuple(f"lulu_{i:03d}.gif" for i in range(1, 9))
    s = Sprite(catalog_with(tmp_path, names=names), tmp_path, DEFAULTS)
    for _ in range(20):
        s.play("idle")
    assert s.movie_cache_size() <= 3


def test_default_track_plays_assets_without_track_record(qapp, tmp_path):
    """默认透明轨也要随机到没有轨道记录的旧素材，否则待机会永远只播一张。"""
    names = ("lulu_001.gif", "lulu_002.gif")
    d = catalog_with(tmp_path, names=names)
    del d["tracks"]["lulu_002.gif"]  # 模拟旧素材缺少轨道记录 → auto
    s = Sprite(d, tmp_path, DEFAULTS)
    played = set()
    for _ in range(50):
        assert s.play("idle") is True
        played.add(Path(s.current_movie().fileName()).name)
    assert played == set(names)


def test_freeze_unfreeze_and_passthrough(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.play("idle"); s.freeze()
    assert s.is_frozen() is True
    s.unfreeze(); assert s.is_frozen() is False
    s.set_passthrough(True); assert s.windowFlags() & Qt.WindowTransparentForInput
    s.set_passthrough(False); assert not (s.windowFlags() & Qt.WindowTransparentForInput)


def test_passthrough_toggle_keeps_window_visible(qapp, tmp_path):
    """切穿透不能让噜噜消失：`setWindowFlags` 会重建原生窗口并隐藏它，必须重新 show。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.show()
    assert s.isVisible() is True
    s.set_passthrough(True)
    assert s.isVisible() is True
    s.set_passthrough(False)
    assert s.isVisible() is True
    s.hide()


def test_always_on_top_toggle_keeps_window_visible(qapp, tmp_path):
    """同一类缺陷：改窗口标志后不能因为 `isVisible()` 已变 False 而漏掉 show。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.show()
    s.set_always_on_top(False)
    assert s.isVisible() is True
    s.set_always_on_top(True)
    assert s.isVisible() is True
    s.hide()


def test_passthrough_does_not_resurrect_hidden_window(qapp, tmp_path):
    """本就隐藏着的窗口，切穿透不应把它弹出来。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.hide()
    s.set_passthrough(True)
    assert s.isVisible() is False


def test_render_frame_transparent_keeps_alpha(qapp):
    frame = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    frame.putpixel((40, 40), (255, 0, 0, 255))
    img = render_frame(frame, "transparent").toImage()
    assert img.pixelColor(0, 0).alpha() == 0 and img.pixelColor(40, 40).alpha() > 0


def test_render_frame_card_adds_shadow_margin(qapp):
    pm = render_frame(Image.new("RGBA", (80, 80), (200, 40, 40, 255)), "card")
    assert isinstance(pm, QPixmap) and pm.width() > 80


def test_placeholder_and_orange_are_valid(qapp):
    assert placeholder_pixmap(120).width() == 120
    assert Sprite.draw_orange(48).width() == 48


def test_strip_mode_paints_orange_on_visible_side(qapp, tmp_path):
    """贴边缩回时，屏内那一侧必须画桔子，且不再画素材切片。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.play("idle")
    assert s.strip_side is None

    s.set_strip("left")  # 左侧隐藏：屏内可见的是窗口右缘
    assert s.strip_side == "left"
    image = s.grab().toImage()
    assert image.pixelColor(image.width() - 10, image.height() // 2).alpha() > 0
    assert image.pixelColor(10, image.height() // 2).alpha() == 0

    s.set_strip("right")  # 右侧隐藏：屏内可见的是窗口左缘
    image = s.grab().toImage()
    assert image.pixelColor(10, image.height() // 2).alpha() > 0
    assert image.pixelColor(image.width() - 10, image.height() // 2).alpha() == 0

    s.set_strip(None)  # 恢复正常渲染
    assert s.strip_side is None
    image = s.grab().toImage()
    assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() > 0


def test_move_to_emits_moved_only_when_position_changes(qapp, tmp_path):
    """位置真的变了才发 `moved`（气泡按它跟随），原地重设不重复触发。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    got = []
    s.moved.connect(lambda: got.append((s.x(), s.y())))

    s.move_to(300, 400)
    s.move_to(300, 400)
    s.move_to(301, 400)

    assert got == [(300, 400), (301, 400)]


def test_flip_paints_mirrored_frame(qapp, tmp_path):
    """向左走动时窗口水平镜像渲染，否则看起来是倒着走。"""
    frame = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    for x in range(40):
        for y in range(80):
            frame.putpixel((x, y), (255, 0, 0, 255))  # 只有左半有像素
    frame.save(tmp_path / "lulu_001.gif", save_all=True, append_images=[frame], duration=100, loop=0)

    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif"]
    add_unassigned(d, ["lulu_001.gif"], {"lulu_001.gif": "transparent"})
    s = Sprite(d, tmp_path, DEFAULTS)
    assert s.play("idle") is True

    plain = s.grab().toImage()
    width = plain.width()
    assert plain.pixelColor(2, width // 2).alpha() > 0
    assert plain.pixelColor(width - 3, width // 2).alpha() == 0

    s.set_flip(True)
    flipped = s.grab().toImage()
    assert flipped.pixelColor(2, width // 2).alpha() == 0
    assert flipped.pixelColor(width - 3, width // 2).alpha() > 0


def test_rotation_paints_frame_turned_clockwise(qapp, tmp_path):
    """绕屏转弯时窗口整图旋转，让噜噜的脚始终朝着屏幕边缘。"""
    frame = Image.new("RGBA", (80, 80), (0, 0, 0, 0))
    for x in range(80):
        for y in range(40):
            frame.putpixel((x, y), (255, 0, 0, 255))  # 只有上半有像素
    frame.save(tmp_path / "lulu_001.gif", save_all=True, append_images=[frame], duration=100, loop=0)

    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif"]
    add_unassigned(d, ["lulu_001.gif"], {"lulu_001.gif": "transparent"})
    s = Sprite(d, tmp_path, DEFAULTS)
    assert s.play("idle") is True

    plain = s.grab().toImage()
    width, height = plain.width(), plain.height()
    assert plain.pixelColor(width // 2, 2).alpha() > 0
    assert plain.pixelColor(width // 2, height - 3).alpha() == 0

    s.set_rotation(90)  # 顺时针 90°：上半转到右半
    turned = s.grab().toImage()
    assert turned.pixelColor(width - 3, height // 2).alpha() > 0
    assert turned.pixelColor(2, height // 2).alpha() == 0

    s.set_rotation(180)  # 再转 90°：上半转到底半
    upside_down = s.grab().toImage()
    assert upside_down.pixelColor(width // 2, height - 3).alpha() > 0
    assert upside_down.pixelColor(width // 2, 2).alpha() == 0

    s.set_rotation(0)
    restored = s.grab().toImage()
    assert restored.pixelColor(width // 2, 2).alpha() > 0


def test_rotation_keeps_window_size(qapp, tmp_path):
    """素材是正方形，转 90° 不该改变窗口长宽（否则贴边对齐会漂）。"""
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.play("idle")
    before = s.size()
    for deg in (90, 180, 270, 0):
        s.set_rotation(deg)
        assert s.size() == before


def test_click_and_right_click_emit_signals(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    got = []
    s.clicked.connect(lambda: got.append("click"))
    s.right_clicked.connect(lambda p: got.append("right"))
    press(s, (30, 30)); release(s, (30, 30))
    press(s, (30, 30), Qt.RightButton); release(s, (30, 30), Qt.RightButton)
    assert got == ["click", "right"]


def test_small_move_is_click_large_move_is_drag(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    got = []
    s.clicked.connect(lambda: got.append("click"))
    s.drag_finished.connect(lambda p: got.append("drag"))
    press(s, (10, 10))
    move(s, (12, 12))
    release(s, (12, 12))
    press(s, (10, 10))
    move(s, (40, 40))
    release(s, (40, 40))
    assert got == ["click", "drag"]


def test_five_quick_clicks_emit_fast_click(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    got = []
    s.fast_clicked.connect(lambda: got.append("fast"))
    for _ in range(5):
        press(s, (10, 10)); release(s, (10, 10))
    assert got == ["fast"]


def test_release_movies_clears_cache_without_replay(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    assert s.play("idle") is True
    assert s.movie_cache_size() == 1

    replayed = []
    s.asset_missing.connect(lambda: replayed.append("missing"))
    s.release_movies()

    assert s.movie_cache_size() == 0
    assert replayed == []                    # 没有重播：不触发 asset_missing、也没有新缓存


def test_release_movies_then_reload_plays_again(qapp, tmp_path):
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    s.play("idle")
    s.release_movies()
    s.reload()
    assert s.movie_cache_size() == 1


def test_release_movies_releases_file_handle(qapp, tmp_path):
    """句柄真实释放的守卫：`release_movies()` 后同一路径必须可被 `os.replace` 覆盖。

    若实现回退为 `deleteLater()`，析构被推迟到下一次事件循环，文件句柄仍被占用，
    这里的 `os.replace` 会抛 `PermissionError`，本用例即失败。
    """
    gif_path = tmp_path / "lulu_001.gif"
    s = Sprite(catalog_with(tmp_path), tmp_path, DEFAULTS)
    assert s.play("idle") is True
    assert s.movie_cache_size() == 1

    s.release_movies()

    replacement = tmp_path / "replacement.gif"
    make_gif(replacement, size=(64, 64))
    expected = replacement.read_bytes()
    os.replace(replacement, gif_path)          # 不抛异常即句柄已释放
    assert gif_path.read_bytes() == expected   # 内容确已换成新文件
