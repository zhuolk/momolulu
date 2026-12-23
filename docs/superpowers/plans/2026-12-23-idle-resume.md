# 待机素材短暂打断恢复 Implementation Plan

> 后续修订：这里“所有打断都恢复”的原范围会把首次随机结果永久锁死。现行合同以
> `docs/superpowers/specs/2026-12-23-idle-resume-design.md` 为准：仅从最初离开待机起
> 15 秒内返回同一分类才恢复，超时（如 1 分钟生日/唱歌、长睡唤醒）改为重新随机。
> 本计划保留为当时的实施记录。

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 噜噜待机时被短暂打断，回到同一个待机分类时继续播打断前那张素材（从第一帧重播）；只有主动打断后的返回才复用，自然播完、启动、切换待机分类和重建影片时仍随机。

**Architecture:** `catalog.pick()` 接收可选的 `preferred` 文件名，只在它仍是当前候选时优先返回，否则按原逻辑随机。`Sprite.play(category, resume=False)` 按请求分类记住最近一次成功播放的文件，`resume=True` 时把记忆传给 `pick()`。`Behavior` 记录离开待机时的待机分类，`_to_idle()` 仅在目标分类没变时以 `resume=True` 请求待机；`on_play_finished()` 的待机自然播完分支、`start()` 和 `set_idle_category()` 保持随机。

**Tech Stack:** Python、PyQt5（`QMovie`）、pytest。不新增依赖。

**约束：** 设计已由用户确认，见 `docs/superpowers/specs/2026-12-23-idle-resume-design.md`。按仓库约定，注释和文档用中文，不做无关重构，不执行 git commit / push。只改本计划列出的运行时文件、测试和交接文档；实现前先读 `docs/handoff.md` 相关小节。

## Review Focus

- **素材选择边界**：`preferred` 是文件名而不是路径；文件被删、停用或轨道已变化时必须忽略它重新随机。分类回退链仍保持原顺序和 `stroll` 不回退的约束；请求分类为空、实际从 `idle` 回退时，记住的文件也属于该请求分类，不能覆盖 `idle` 自己的记忆。
- **打断类别边界**：只有从待机被点击、拖拽、自动动作、睡觉/唤醒、模块动作等带走、之后通过 `_to_idle()` 返回时才恢复。嵌套打断（如 `confuse` 被 `angry` 覆盖）保留最初离开待机时的记录；打断期间 `set_idle_category()` 改过分类则返回新分类并重新随机，不能误用该分类更早的缓存路径。
- **自然换图不能复用**：`on_play_finished()` 中待机分类自己的非循环素材播完，是“接着挑下一个待机素材”，必须 `resume=False`；首次 `start()`、`set_idle_category()` 立即生效同样不恢复。
- **影片重播与缓存**：恢复同一文件时仍应从第一帧开始；缓存中还有该 `QMovie` 就走现有 `movie is not _current_movie` 分支重启，被 LRU 淘汰时按原文件名重新加载。循环/单次属性、渲染轨道和 `play_finished` 归属仍取决于实际选中的文件。
- **回归范围**：不改其他表情、提醒、挂机、模块的随机选择规则；更新所有被 `Behavior` 调用的测试假精灵 `play` 签名，并保留现有断言。最后同步交接文档和测试计数，不提交代码。

---

### Task 1: 素材选择支持优先复用上次文件

**Files:**
- Modify: `pet/catalog.py:263-292`（`pick`）
- Test: `tests/test_catalog.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_catalog.py` 的素材选择测试区新增。第一个测试用 `random.Random(1)`、`random.Random(2)`、`random.Random(3)` 时旧随机逻辑都会选中 `lulu_001.gif`，用来确保旧的“忽略 preferred”确实会失败；同时覆盖回退分类。

```python
def test_pick_reuses_preferred_asset_when_still_eligible(tmp_path):
    prep(tmp_path, ("lulu_001.gif", "lulu_002.gif", "lulu_003.gif"))
    d = default_categories()
    d["categories"]["idle"]["files"] = [
        "lulu_001.gif", "lulu_002.gif", "lulu_003.gif",
    ]
    for seed in (1, 2, 3):
        picked = pick(
            d, "idle", tmp_path, rng=random.Random(seed),
            preferred="lulu_003.gif",
        )
        assert picked.name == "lulu_003.gif"
    # confuse 没有独立素材，实际从 idle 回退，也优先该回退链里的上次文件
    assert pick(
        d, "confuse", tmp_path, rng=random.Random(1),
        preferred="lulu_002.gif",
    ).name == "lulu_002.gif"


def test_pick_ignores_ineligible_preferred_asset(tmp_path):
    names = ("lulu_001.gif", "lulu_002.gif", "lulu_003.gif")
    prep(tmp_path, names)
    d = default_categories()
    d["categories"]["idle"]["files"] = list(names)

    set_enabled(d, "lulu_003.gif", False)
    assert pick(
        d, "idle", tmp_path, rng=random.Random(1),
        preferred="lulu_003.gif",
    ).name in {"lulu_001.gif", "lulu_002.gif"}

    d2 = default_categories()
    d2["categories"]["idle"]["files"] = list(names)
    set_track(d2, "lulu_003.gif", "card")
    assert pick(
        d2, "idle", tmp_path, track="transparent",
        rng=random.Random(1), preferred="lulu_003.gif",
    ).name in {"lulu_001.gif", "lulu_002.gif"}

    d3 = default_categories()
    d3["categories"]["idle"]["files"] = list(names)
    assert pick(
        d3, "idle", tmp_path, rng=random.Random(1),
        preferred="lulu_999.gif",
    ).name in set(names)
```

- [ ] **Step 2: 运行测试确认红灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_catalog.py -k preferred`
预期：旧 `pick` 不识别 `preferred`，用例因 `TypeError` 失败。若测试收集失败，先检查关键字是否误加到辅助函数而不是 `pick`。

- [ ] **Step 3: 最小实现**

在 `pet/catalog.py` 的 `pick` 签名末尾加 `preferred: str | None = None`，docstring 说明它是上次实际选中的文件名，仅当仍在当前回退链与轨道候选中才复用，否则随机。定义局部选择函数并让“遍历 `FALLBACK`”和“索引全空扫目录”两条候选路径都使用它，不能只在第一条路径支持：

```python
def _choose(candidates: Iterable[str]) -> Path:
    if preferred in candidates:
        return processed_dir / preferred
    return processed_dir / rng.choice(sorted(candidates))
```

`candidates` 必须是已通过存在性、`enabled`、轨道过滤后的集合；`preferred` 缺失或不在集合中自然回退为随机。不要改变候选排序、`FALLBACK`、`stroll` 特判或 `rng` 行为。

- [ ] **Step 4: 运行测试确认绿灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_catalog.py`
预期：退出码 0；已有启用/轨道/回退/随机测试也全部通过。

---

### Task 2: Sprite 按分类记住最近选中的文件并支持恢复

**Files:**
- Modify: `pet/sprite.py:146-156`（初始化）、`pet/sprite.py:330-379`（`play`）
- Test: `tests/test_sprite.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_sprite.py` 加 `from PyQt5.QtCore import QEvent, QPoint, Qt` 已有导入即可。用 `monkeypatch` 替换 `pet.sprite.pick`，让测试确定性，不靠随机碰巧相同。

```python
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
```

再补一个小用例：全新的 `Sprite` 直接 `play("idle", resume=True)` 时 `pick` 收到的 `preferred` 是 `None`，仍能正常播放。保留已有 `test_playing_the_same_asset_does_not_restart_it` 等测试全绿。

- [ ] **Step 2: 运行测试确认红灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_sprite.py -k resume`
预期：失败，旧 `Sprite.play` 不接受 `resume`/不向 `pick` 传 `preferred`。

- [ ] **Step 3: 最小实现**

在 `Sprite.__init__` 初始化 `self._last_asset_by_category: dict[str, str] = {}`。`play` 签名改为 `def play(self, category: str, *, resume: bool = False) -> bool`。在调用 `pick` 时增加：

```python
preferred = self._last_asset_by_category.get(category) if resume else None
path = pick(
    self._catalog, category, self._processed_dir,
    track=wanted, preferred=preferred,
)
```

`_acquire_movie(path)` 成功后再写 `self._last_asset_by_category[category] = path.name`，确保只记实际成功加载的文件，并且按“请求分类”记（`confuse` 回退到 `idle` 文件时不会覆盖 `idle` 的键）。不修改 `pick` 失败占位逻辑、帧/轨道判断、循环属性和 `play_finished` 发出逻辑；继续沿用现有 `movie is not _current_movie` 分支停止旧影片并 `movie.start()` 从第一帧重播。`release_movies()`/`reload()` 不改：释放缓存保留文件名记忆，重新加载时 `resume=True` 可选回同一文件；`reload()` 走默认 `resume=False` 仍随机。

- [ ] **Step 4: 运行测试确认绿灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_sprite.py`
预期：退出码 0。

---

### Task 3: Behavior 区分打断返回与自然换图

**Files:**
- Modify: `pet/behavior.py:55-70`（`__init__`）、`90-96`（`set_idle_category`）、`116-141`（`request`）、`158-170`（拖拽开始）、`245-249`（`_to_idle`）
- Test: `tests/test_behavior.py`

- [ ] **Step 1: 更新测试假精灵并写失败测试**

让 `FakeSprite` 接受可选关键字并记录恢复标记，同时保留 `played` 以兼容现有断言；`NoSleepSprite`、`NoMoveSprite`、`NoIntroSprite`、`SparseSprite` 覆写 `play` 时同步接收 `*, resume=False` 并转发/记录，不能吞掉标记。只改 `tests/test_behavior.py` 里被 `Behavior` 调用的假精灵；`test_edge_hide.py`、`test_stroll.py`、`test_wander.py` 的 FakeSprite 不参与 `Behavior.play`，无需改动。

```python
class FakeSprite:
    def __init__(self):
        self.played = []
        self.resume_flags = []
        self.frozen = False

    def play(self, category, *, resume=False):
        self.played.append(category)
        self.resume_flags.append(resume)
        return True
```

新增断言覆盖以下情形：

```python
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
```

另补一个覆盖睡觉/唤醒来检查 `_insert_awake` 后仍回到待机恢复的用例（可复用现有 `NoIntroSprite`/现有唤醒测试路径）；`set_idle_category` 在打断期间改到别的分类再改回来也按“已改过”处理，应清掉恢复记忆且回到待机时 `resume=False`。这些新用例只断言需要改变的行为，避免依赖内部私有字段。

- [ ] **Step 2: 运行测试确认红灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_behavior.py`
预期：新增恢复断言失败（旧 `_to_idle` 总是默认 `resume=False`），或旧 `FakeSprite` 不接受 `resume`；已有测试应仍可收集。

- [ ] **Step 3: 最小实现**

1. `__init__` 增加 `self._resume_idle_category: str | None = None`。
2. 增加小辅助 `_remember_interrupted_idle()`：仅当 `self._priority == PRIORITY_IDLE` 且 `self._state == state_of(self._idle_category)` 时把 `self._idle_category` 写入 `_resume_idle_category`。`request` 在 `_sprite.play(category, resume=resume)` 成功之后、修改 priority/state 之前，若新 `category != self._idle_category` 就调用它；嵌套打断/同级用户动作此时已不在 idle 优先级，不会覆盖原记录。`on_drag_started` 在把 priority 改为 DRAG 前也调用它，保证待机直接拖走会记录。
3. `set_idle_category` 确认分类确实变化后清空 `self._resume_idle_category = None`，再保留现有行为：若 `_priority == PRIORITY_IDLE` 立即以默认 `resume=False` 请求新分类；打断期间只改字段，返回时 `_to_idle` 按无恢复记录处理。
4. `request` 增加关键字参数 `resume: bool = False`（放在 `max_ms` 后），调用 `self._sprite.play(category, resume=resume)`。只有 `_to_idle()` 会传 `True` 候选，其他 caller 保持默认。
5. `_to_idle()`：

```python
def _to_idle(self) -> None:
    resume = self._resume_idle_category == self._idle_category
    self._resume_idle_category = None
    self._priority = PRIORITY_IDLE
    self._state_category = None
    self._next_auto_at = self._clock() + timedelta(seconds=self._wander_gap())
    self.request(self._idle_category, PRIORITY_IDLE, once=False, resume=resume)
```

6. `on_play_finished` 中 `self._state == state_of(self._idle_category)` 的自然播完分支保持 `request(..., once=False)` 不传 `resume`；它接着随机挑下一张是产品要求。`on_play_finished` 的其他分支、`tick` 超时、`on_drag_finished`、`wake`、`on_stroll_finished` 都经 `_to_idle` 返回，不要各自另写恢复。`on_fast_click`/`on_user_click` 等保持原优先级与延时逻辑。

- [ ] **Step 4: 运行测试确认绿灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_behavior.py`
预期：退出码 0；原有点击/连点/拖拽/散步/睡眠/自动动作用例也全过。

---

### Task 4: PetApp 真实点击接线回归

**Files:**
- Test: `tests/test_smoke.py`

- [ ] **Step 1: 写失败测试**

在 `tests/test_smoke.py` 的点击冒烟测试附近添加真实 `PetApp → Behavior → Sprite` 回归，使用 `monkeypatch` 固定素材落点，使旧实现必现“换了一张”。

```python
def test_click_interruption_resumes_the_same_idle_movie(qapp, tmp_path, monkeypatch):
    app = PetApp(root=build_root(tmp_path))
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
    app.shutdown()
```

若 `PetApp` 启动阶段有其他待机分类的播放导致 `confuse` 不生效，先确认测试夹具 `_default_non_birthday_date` 下是 `IDLE` 且无模块占用，再按真实行为调用；不要为了让测试过而额外加生产钩子。

- [ ] **Step 2: 运行测试确认红灯**

运行：`python -m pytest -q -p no:cacheprovider tests/test_smoke.py -k click_interruption`
预期：旧实现回待机时由 `fake_pick` 再选 `other`，文件与 `original` 不同而失败（或旧 `pick` 不接受 `preferred` 而失败）。

- [ ] **Step 3: 跑通实现并确认绿灯**

前面 Tasks 1–3 的实现应已足以通过；不要新增生产代码绕过分层。运行：`python -m pytest -q -p no:cacheprovider tests/test_smoke.py -k click_interruption`
预期：退出码 0，且 `app.shutdown()` 后无残留窗口/定时器。

---

### Task 5: 同步交接文档并做全量验证

**Files:**
- Modify: `docs/handoff.md`（待机素材相关段落）
- Modify: `AGENTS.md`（仅测试计数需要时）

- [ ] **Step 1: 更新文档**

先 `grep` 定位 `docs/handoff.md` 待机/随机/生日段落，补明：待机素材被短暂打断后回同一待机分类恢复打断前同一张，从第一帧重播；自然播完、首次启动、切换待机分类、缩放/热更重建仍随机；被删/停用/换轨则在候选中退回随机。保持文字简洁，不把本计划全文复制进去。若收集到的测试总数与 `AGENTS.md` 顶部“0.3.2 共 422 个用例”不一致（新增测试会改变总数），以 `--collect-only` 实际统计更新该数字。

- [ ] **Step 2: 运行相关测试**

运行：`python -m pytest -q -p no:cacheprovider tests/test_catalog.py tests/test_sprite.py tests/test_behavior.py tests/test_smoke.py`
预期：退出码 0。

- [ ] **Step 3: 运行全量测试和收集计数**

运行：`python -m pytest -q -p no:cacheprovider`
预期：无本机 `N passed` 汇总也要以退出码 0 为准。

运行：`python -m pytest --collect-only -q -p no:cacheprovider`
预期：退出码 0；统计的用例数与 `AGENTS.md` 同步后的数字一致。

- [ ] **Step 4: 检查改动范围**

运行：`git diff --check`（退出码 0）和 `git status --short`。确认只包含本次相关文件、没有缓存/临时文件、不改用户无关改动，**不执行 commit 或 push**。最终向用户汇报实现行为、验证结果和未提交状态。
