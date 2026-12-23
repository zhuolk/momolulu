"""待机自动横穿：在所在屏的工作区里左右走一段，不绕整屏、不旋转。

路线按**整屏**选出当前所在屏幕，再在该屏工作区中水平移动：窗口中心在屏幕
（工作区）中线右边就往左走，否则往右走。左右专用素材本身已朝行进方向，
不再按方向镜像；起步时只清掉其他动作可能遗留的镜像。
"""

from __future__ import annotations

from typing import Callable

IDLE_MOVE_SPEED_PX = 7  # 每个心跳（100ms）位移的像素，约 70px/秒


def _screen_index(sprite, screens: list[tuple[int, int, int, int]]) -> int | None:
    """窗口中心落在哪块整屏里；找不到就按主屏（下标 0）。"""
    if not screens:
        return None
    x = sprite.x() + sprite.width() / 2
    y = sprite.y() + sprite.height() / 2
    for index, (sx, sy, sw, sh) in enumerate(screens):
        if sx <= x < sx + sw and sy <= y < sy + sh:
            return index
    return 0


def _work_rect(
    index: int,
    screens: list[tuple[int, int, int, int]],
    bounds: list[tuple[int, int, int, int]] | None,
) -> tuple[int, int, int, int]:
    if bounds is not None and index < len(bounds):
        return bounds[index]
    return screens[index]


def direction_for(
    sprite,
    screens: list[tuple[int, int, int, int]],
    bounds: list[tuple[int, int, int, int]] | None = None,
) -> str | None:
    """返回自动横穿该走的方向；没有屏幕或正在贴边隐藏时返回 None。"""
    if getattr(sprite, "strip_side", None) is not None:
        return None
    index = _screen_index(sprite, screens)
    if index is None:
        return None
    wx, _wy, ww, _wh = _work_rect(index, screens, bounds)
    center = sprite.x() + sprite.width() / 2
    return "left" if center >= wx + ww / 2 else "right"


class IdleMover:
    """把自动横穿的方向翻译成沿工作区中线的水平位移。"""

    def __init__(
        self,
        sprite,
        screens_provider: Callable[[], list[tuple[int, int, int, int]]],
        speed_px: int = IDLE_MOVE_SPEED_PX,
        on_finished: Callable[[], None] | None = None,
        bounds_provider: Callable[[], list[tuple[int, int, int, int]]] | None = None,
    ):
        self._sprite = sprite
        self._screens_provider = screens_provider
        self._bounds_provider = bounds_provider
        self._speed_px = max(1, int(speed_px))
        self._on_finished = on_finished
        self._direction: str | None = None
        self._target_x = 0
        self._active = False

    @property
    def active(self) -> bool:
        """是否正在自动横穿。"""
        return self._active

    def start(self, direction: str) -> bool:
        """朝指定方向起步；无屏幕、贴边隐藏或方向无效时返回 False。"""
        if direction not in ("left", "right"):
            return False
        if getattr(self._sprite, "strip_side", None) is not None:
            return False
        screens = list(self._screens_provider() or [])
        index = _screen_index(self._sprite, screens)
        if index is None:
            return False
        bounds = None
        if self._bounds_provider is not None:
            bounds = list(self._bounds_provider() or [])
        wx, _wy, ww, _wh = _work_rect(index, screens, bounds)
        self._direction = direction
        self._target_x = wx if direction == "left" else wx + ww - self._sprite.width()
        self._active = True
        self._sprite.set_flip(False)
        return True

    def tick(self) -> None:
        """走一步；到达工作区边缘就停下并回调 `on_finished`。"""
        if not self._active or getattr(self._sprite, "strip_side", None) is not None:
            return
        x = self._sprite.x()
        if self._direction == "left":
            if x <= self._target_x:
                self._finish()
                return
            next_x = max(self._target_x, x - self._speed_px)
        else:
            if x >= self._target_x:
                self._finish()
                return
            next_x = min(self._target_x, x + self._speed_px)
        self._sprite.move_to(next_x, self._sprite.y())
        if next_x == self._target_x:
            self._finish()

    def stop(self) -> None:
        """中止自动横穿并清掉镜像（不触发完成回调）。"""
        self._active = False
        self._sprite.set_flip(False)

    def _finish(self) -> None:
        self._active = False
        self._sprite.set_flip(False)
        if self._on_finished is not None:
            self._on_finished()
