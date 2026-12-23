"""自动横穿：按整屏定位，在所在屏的工作区里左右直走一条线。"""

from pet.idle_move import IDLE_MOVE_SPEED_PX, IdleMover, direction_for


PRIMARY = (0, 0, 1920, 1080)
LEFT_OF_PRIMARY = (-1920, 0, 1920, 1080)
WORK = (0, 0, 1920, 1032)
WORK_LEFT_OF_PRIMARY = (-1920, 0, 1920, 1032)


class FakeSprite:
    def __init__(self, x=100, y=300, w=120, h=120):
        self._x, self._y = int(x), int(y)
        self._w, self._h = w, h
        self.strip_side = None
        self.flips = []
        self.rotations = []
        self.moves = []

    def x(self):
        return self._x

    def y(self):
        return self._y

    def width(self):
        return self._w

    def height(self):
        return self._h

    def move_to(self, x, y):
        self._x, self._y = int(x), int(y)
        self.moves.append((self._x, self._y))

    def set_flip(self, on):
        self.flips.append(bool(on))

    def set_rotation(self, deg):
        self.rotations.append(int(deg))


def make(sprite=None, screens=(PRIMARY,), bounds=None, speed_px=IDLE_MOVE_SPEED_PX):
    sprite = sprite if sprite is not None else FakeSprite()
    done = []
    mover = IdleMover(
        sprite,
        lambda: list(screens),
        speed_px=speed_px,
        on_finished=lambda: done.append("done"),
        bounds_provider=(lambda: list(bounds)) if bounds is not None else None,
    )
    return sprite, mover, done


def test_direction_uses_work_area_midline():
    sprite = FakeSprite(x=520, y=300, w=120, h=120)  # 中心 580
    narrow_work = (0, 0, 1000, 752)
    assert direction_for(sprite, [PRIMARY], [narrow_work]) == "left"  # 1000/2=500
    assert direction_for(sprite, [PRIMARY], None) == "right"  # 整屏中线 960


def test_direction_exactly_on_midline_is_treated_as_right_half():
    sprite = FakeSprite(x=900, y=300, w=120, h=120)
    assert direction_for(sprite, [PRIMARY], [WORK]) == "left"


def test_direction_uses_full_screen_to_find_a_negative_coordinate_monitor():
    sprite = FakeSprite(x=-1700, y=300, w=120, h=120)
    screens = [PRIMARY, LEFT_OF_PRIMARY]
    bounds = [WORK, WORK_LEFT_OF_PRIMARY]
    assert direction_for(sprite, screens, bounds) == "right"


def test_direction_is_none_without_screens_or_when_edge_hidden():
    assert direction_for(FakeSprite(), [], [WORK]) is None
    sprite = FakeSprite()
    sprite.strip_side = "left"
    assert direction_for(sprite, [PRIMARY], [WORK]) is None


def test_move_left_steps_straight_until_the_work_area_left_edge():
    sprite, mover, done = make(FakeSprite(x=500, y=300), bounds=(WORK,))
    assert mover.start("left") is True
    assert sprite.flips[-1] is False  # lulu_014 原图朝左，不需要镜像
    assert mover.active is True

    mover.tick()
    assert (sprite.x(), sprite.y()) == (500 - IDLE_MOVE_SPEED_PX, 300)

    for _ in range(100):
        mover.tick()
    assert (sprite.x(), sprite.y()) == (WORK[0], 300)
    assert mover.active is False and done == ["done"]
    assert sprite.flips[-1] is False  # 到边回待机时恢复原朝向
    assert all(flag is False for flag in sprite.flips)
    count = len(sprite.moves)
    mover.tick()
    assert len(sprite.moves) == count  # 完成后不再移动/重复回调
    assert done == ["done"]


def test_move_right_stops_at_work_area_right_edge_not_screen_edge():
    work = (0, 0, 1000, 752)
    sprite, mover, done = make(FakeSprite(x=100, y=300), bounds=(work,))
    assert mover.start("right") is True
    assert sprite.flips[-1] is False  # 往右走用原朝向
    for _ in range(300):
        mover.tick()
    assert (sprite.x(), sprite.y()) == (1000 - 120, 300)
    assert mover.active is False and done == ["done"]


def test_last_short_step_snaps_to_target():
    sprite, mover, done = make(FakeSprite(x=10, y=300), speed_px=8)
    mover.start("left")
    mover.tick()
    assert sprite.x() == 2 and mover.active is True and done == []
    mover.tick()
    assert sprite.x() == 0 and mover.active is False and done == ["done"]


def test_both_idle_directions_move_slightly_slower():
    """左右横穿统一放慢到每个心跳 7px（约 70px/s）。"""
    left, left_mover, _ = make(FakeSprite(x=500, y=300))
    left_mover.start("left")
    left_mover.tick()
    assert left.x() == 493

    right, right_mover, _ = make(FakeSprite(x=500, y=300))
    right_mover.start("right")
    right_mover.tick()
    assert right.x() == 507


def test_stop_aborts_without_finishing_callback():
    sprite, mover, done = make(FakeSprite(x=500, y=300))
    mover.start("left")
    mover.tick()
    stopped_at = sprite.x()
    mover.stop()
    mover.tick()
    assert mover.active is False and sprite.x() == stopped_at and done == []
    assert sprite.flips[-1] is False


def test_cannot_start_without_screen_or_when_hidden():
    _, mover, _ = make(screens=())
    assert mover.start("left") is False and mover.active is False
    sprite, mover, _ = make()
    sprite.strip_side = "right"
    assert mover.start("left") is False


def test_edge_hidden_pet_does_not_move_even_if_mover_was_active():
    sprite, mover, _ = make(FakeSprite(x=500, y=300))
    mover.start("left")
    sprite.strip_side = "left"
    mover.tick()
    assert sprite.x() == 500


def test_uses_bounds_of_the_screen_the_pet_is_actually_on():
    sprite = FakeSprite(x=-200, y=300)
    screens = [PRIMARY, LEFT_OF_PRIMARY]
    bounds = [WORK, WORK_LEFT_OF_PRIMARY]
    _, mover, done = make(sprite=sprite, screens=screens, bounds=bounds)
    assert mover.start("right") is True
    for _ in range(400):
        mover.tick()
    assert sprite.x() == WORK_LEFT_OF_PRIMARY[0] + WORK_LEFT_OF_PRIMARY[2] - sprite.width()
    assert done == ["done"]
