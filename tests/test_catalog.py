import json, random
from pathlib import Path
from pet.catalog import (CATEGORIES, FALLBACK, default_categories, load_categories, save_categories,
                         existing_files, add_unassigned, set_track, loops_of, set_loop, pick,
                         assign_file, forget_file, missing_files, enabled_of, set_enabled)


def prep(tmp_path, files=("lulu_001.gif",)):
    for n in files:
        (tmp_path / n).write_bytes(b"GIF89a")
    return tmp_path


def test_default_structure_and_fallback_chain():
    d = default_categories()
    assert set(CATEGORIES) | {"unassigned"} <= set(d["categories"]) and d["version"] == 4
    for c in CATEGORIES:
        assert FALLBACK[c][0] == c
        if c not in ("stroll", "move-left", "move-right"):  # 走路/散步方向感强，不回退
            assert FALLBACK[c][-1] == "unassigned"
    assert FALLBACK["drink"] == ("drink", "eat", "idle", "unassigned")


def test_shipped_hungry_idle_shares_the_unhappy_idle_asset():
    path = Path(__file__).resolve().parents[1] / "assets" / "categories.json"
    data = load_categories(path)
    assert "hungry-idle" in CATEGORIES
    assert data["categories"]["hungry-idle"]["files"] == ["lulu_032.gif"]
    assert data["categories"]["unhappy-idle"]["files"] == ["lulu_032.gif"]
    assert loops_of(data, "lulu_032.gif") is True
    assert enabled_of(data, "lulu_032.gif") is True


def test_stroll_never_falls_back_to_other_categories(tmp_path):
    """散步只认 stroll：该类没素材就返回 None（调用方提示缺失），不借待机素材凑数。"""
    assert FALLBACK["stroll"] == ("stroll",)
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif"]  # 索引非空，但 stroll 是空的
    assert pick(d, "stroll", prep(tmp_path, ("lulu_001.gif",))) is None


def test_left_and_right_moves_never_fall_back_to_other_categories(tmp_path):
    """自动横穿只播对应方向的素材：缺了就放弃，不能借待机/其他动作原地假走。"""
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif"]
    processed = prep(tmp_path, ("lulu_001.gif",))
    for category in ("move-left", "move-right"):
        assert FALLBACK[category] == (category,)
        assert pick(d, category, processed) is None


def test_new_categories_fall_back_to_the_closest_old_one():
    """新增分类缺素材时按语义就近降级，不要直接掉到 unassigned。"""
    assert set(CATEGORIES) >= {
        "showup", "awake", "move-left", "move-right", "think", "sport", "anxious", "confuse",
    }
    # `cry` / `surprise` 的触发点已下线，分类一并摘除
    assert "cry" not in CATEGORIES and "surprise" not in CATEGORIES
    assert "cry" not in FALLBACK and "surprise" not in FALLBACK
    assert "move" not in CATEGORIES and "move" not in FALLBACK
    assert FALLBACK["anxious"][:2] == ("anxious", "angry")


def test_load_categories_drops_removed_move_category(tmp_path):
    """旧索引里的笼统 move 已拆成左右两个分类，载入后不能把它重新补回来。"""
    d = default_categories()
    d["categories"]["move"] = {"files": ["lulu_019.gif"], "track": "auto"}
    d["categories"]["move-left"]["files"] = ["lulu_014.gif"]
    d["categories"]["move-right"]["files"] = ["lulu_019.gif"]
    p = tmp_path / "categories.json"
    save_categories(p, d)
    loaded = load_categories(p)
    assert "move" not in loaded["categories"]
    assert loaded["categories"]["move-left"]["files"] == ["lulu_014.gif"]
    assert loaded["categories"]["move-right"]["files"] == ["lulu_019.gif"]


def test_load_missing_corrupt_or_wrong_shape_returns_default(tmp_path):
    assert load_categories(tmp_path / "nope.json") == default_categories()
    bad = tmp_path / "bad.json"; bad.write_text("{ not json", encoding="utf-8")
    assert load_categories(bad) == default_categories()
    wrong = tmp_path / "wrong.json"; wrong.write_text(json.dumps({"version": 2, "categories": "oops"}), encoding="utf-8")
    assert load_categories(wrong) == default_categories()


def test_save_reload_roundtrip_and_missing_categories_backfilled(tmp_path):
    p = tmp_path / "c.json"
    save_categories(p, {"version": 2, "categories": {"idle": {"files": ["lulu_001.gif"], "track": "auto"}}})
    d = load_categories(p)
    assert d["categories"]["idle"]["files"] == ["lulu_001.gif"]
    assert set(CATEGORIES) <= set(d["categories"])


def test_existing_files_filters_ghosts(tmp_path):
    prep(tmp_path)
    assert existing_files(["lulu_001.gif", "ghost.gif"], tmp_path) == ["lulu_001.gif"]


def test_pick_returns_none_when_no_assets_at_all(tmp_path):
    d = default_categories()
    assert pick(d, "idle", prep(tmp_path, files=())) is None


def test_pick_falls_back_category_to_idle_to_unassigned(tmp_path):
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif"]
    assert pick(d, "drink", prep(tmp_path)).name == "lulu_001.gif"
    d2 = default_categories()
    d2["categories"]["unassigned"]["files"] = ["lulu_001.gif"]
    assert pick(d2, "sleep", prep(tmp_path)).name == "lulu_001.gif"


def test_pick_ignores_missing_index_entries_but_uses_rest(tmp_path):
    """Review Focus #2"""
    d = default_categories()
    d["categories"]["idle"]["files"] = ["ghost.gif", "lulu_001.gif"]
    assert pick(d, "idle", prep(tmp_path)).name == "lulu_001.gif"
    d["categories"]["idle"]["files"] = ["ghost_a.gif", "ghost_b.gif"]
    assert pick(d, "idle", prep(tmp_path)) is None


def test_pick_prefers_requested_track(tmp_path):
    prep(tmp_path, ("lulu_001.gif", "lulu_002.gif"))
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif", "lulu_002.gif"]
    set_track(d, "lulu_001.gif", "card"); set_track(d, "lulu_002.gif", "transparent")
    for _ in range(20):
        assert pick(d, "idle", tmp_path, track="transparent").name == "lulu_002.gif"
    assert pick(d, "idle", tmp_path, track="card").name == "lulu_001.gif"


def test_pick_treats_unrecorded_track_as_transparent(tmp_path):
    """旧素材没有轨道记录，但按透明轨渲染，应与其他透明素材一起随机。"""
    prep(tmp_path, ("lulu_001.gif", "lulu_002.gif", "lulu_003.gif"))
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif", "lulu_002.gif", "lulu_003.gif"]
    set_track(d, "lulu_001.gif", "card"); set_track(d, "lulu_002.gif", "transparent")
    # lulu_003.gif 没有 tracks 记录，按约定属于透明分支。
    rng = random.Random(7)
    picked = {pick(d, "idle", tmp_path, track="transparent", rng=rng).name for _ in range(50)}
    assert picked == {"lulu_002.gif", "lulu_003.gif"}
    assert pick(d, "idle", tmp_path, track="card", rng=random.Random(7)).name == "lulu_001.gif"


def test_pick_is_deterministic_with_seeded_rng(tmp_path):
    prep(tmp_path, ("lulu_001.gif", "lulu_002.gif"))
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif", "lulu_002.gif"]
    a = pick(d, "idle", tmp_path, rng=random.Random(7))
    b = pick(d, "idle", tmp_path, rng=random.Random(7))
    assert a.name == b.name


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


def test_add_unassigned_avoids_duplicates():
    d = default_categories()
    add_unassigned(d, ["lulu_001.gif"], {"lulu_001.gif": "transparent"})
    add_unassigned(d, ["lulu_001.gif"], {"lulu_001.gif": "transparent"})
    assert d["categories"]["unassigned"]["files"] == ["lulu_001.gif"]


def test_loops_defaults_to_loopable_and_survives_roundtrip(tmp_path):
    """没登记的素材算可循环；标了「只播一次」的要能存下来再读回来。"""
    d = default_categories()
    assert loops_of(d, "lulu_001.gif") is True
    set_loop(d, "lulu_001.gif", False)
    assert loops_of(d, "lulu_001.gif") is False

    p = tmp_path / "c.json"
    save_categories(p, d)
    assert loops_of(load_categories(p), "lulu_001.gif") is False


def test_load_categories_ignores_non_boolean_loop_values(tmp_path):
    p = tmp_path / "c.json"
    save_categories(p, {"version": 3, "categories": {}, "loops": {"lulu_001.gif": "no"}})
    assert loops_of(load_categories(p), "lulu_001.gif") is True


def test_enabled_defaults_to_true_and_survives_roundtrip(tmp_path):
    """没登记的素材算启用；标了「不启用」的要能存下来再读回来。"""
    d = default_categories()
    assert enabled_of(d, "lulu_001.gif") is True
    set_enabled(d, "lulu_001.gif", False)
    assert enabled_of(d, "lulu_001.gif") is False

    p = tmp_path / "c.json"
    save_categories(p, d)
    assert enabled_of(load_categories(p), "lulu_001.gif") is False


def test_load_categories_ignores_non_boolean_enabled_values(tmp_path):
    p = tmp_path / "c.json"
    save_categories(p, {"version": 4, "categories": {}, "enabled": {"lulu_001.gif": "no"}})
    assert enabled_of(load_categories(p), "lulu_001.gif") is True


def test_pick_skips_disabled_assets(tmp_path):
    """不启用的素材不参与播放：同类里只剩它时等同于没素材。"""
    prep(tmp_path, ("lulu_001.gif", "lulu_002.gif"))
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif", "lulu_002.gif"]
    set_enabled(d, "lulu_002.gif", False)
    for _ in range(20):
        assert pick(d, "idle", tmp_path).name == "lulu_001.gif"

    set_enabled(d, "lulu_001.gif", False)
    assert pick(d, "idle", tmp_path) is None


def test_shipped_sleep_assets_are_enabled():
    """哄睡入场和循环素材不能禁用，否则会回退到 idle，永远接不到 sleep2。"""
    cats = Path(__file__).resolve().parents[1] / "assets" / "categories.json"
    data = load_categories(cats)
    assert enabled_of(data, "lulu_037.gif") is True
    assert enabled_of(data, "lulu_038.gif") is True


def test_shipped_idle_move_assets_use_dedicated_directions():
    """向左用 lulu_014 且不再待机，向右用 lulu_019，旧笼统 move 分类不能再出现。"""
    root = Path(__file__).resolve().parents[1] / "assets"
    data = load_categories(root / "categories.json")
    assert "move" not in data["categories"]
    assert data["categories"]["move-left"]["files"] == ["lulu_014.gif"]
    assert data["categories"]["move-right"]["files"] == ["lulu_019.gif"]
    assert "lulu_014.gif" not in data["categories"]["idle"]["files"]
    assert pick(data, "move-left", root / "processed").name == "lulu_014.gif"
    assert pick(data, "move-right", root / "processed").name == "lulu_019.gif"


def test_shipped_sport_asset_is_ready_for_sit_reminder():
    """久坐提醒的 sport 分类要用已启用的 lulu_034，不能再留在待机池。"""
    root = Path(__file__).resolve().parents[1] / "assets"
    data = load_categories(root / "categories.json")
    assert "lulu_034.gif" in data["categories"]["sport"]["files"]
    assert "lulu_034.gif" not in data["categories"]["idle"]["files"]
    assert enabled_of(data, "lulu_034.gif") is True
    assert pick(data, "sport", root / "processed").name == "lulu_034.gif"


def test_pick_scan_fallback_also_skips_disabled(tmp_path):
    """索引整体为空、退化成扫目录时同样要跳过不启用的素材。"""
    prep(tmp_path, ("lulu_001.gif",))
    d = default_categories()
    set_enabled(d, "lulu_001.gif", False)
    assert pick(d, "idle", tmp_path) is None


def test_assign_file_moves_between_categories_and_refreshes_track(tmp_path):
    """归位要摘干净原分类；混轨时分类聚合轨道回落 auto。"""
    prep(tmp_path, ("lulu_001.gif", "lulu_002.gif"))
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif", "lulu_002.gif"]
    set_track(d, "lulu_001.gif", "transparent")
    set_track(d, "lulu_002.gif", "transparent")
    assert d["categories"]["idle"]["track"] == "transparent"

    assign_file(d, "lulu_001.gif", "sleep")
    set_track(d, "lulu_002.gif", "card")
    assert d["categories"]["idle"]["files"] == ["lulu_002.gif"]
    assert d["categories"]["idle"]["track"] == "card"  # 剩一张就取其轨道
    assert d["categories"]["sleep"]["files"] == ["lulu_001.gif"]

    assign_file(d, "lulu_002.gif", "sleep")
    assert d["categories"]["sleep"]["track"] == "auto"  # 混轨


def test_assign_file_can_take_several_categories_at_once():
    d = default_categories()
    assign_file(d, "lulu_003.gif", ["eat", "drink"])
    assert d["categories"]["eat"]["files"] == ["lulu_003.gif"]
    assert d["categories"]["drink"]["files"] == ["lulu_003.gif"]


def test_forget_file_drops_category_track_loop_and_enabled(tmp_path):
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif"]
    set_track(d, "lulu_001.gif", "transparent")
    set_loop(d, "lulu_001.gif", False)
    set_enabled(d, "lulu_001.gif", False)

    forget_file(d, "lulu_001.gif")
    assert d["categories"]["idle"]["files"] == [] and d["categories"]["idle"]["track"] == "auto"
    assert "lulu_001.gif" not in d["tracks"] and "lulu_001.gif" not in d["loops"]
    assert "lulu_001.gif" not in d["enabled"]


def test_missing_files_lists_only_ghosts(tmp_path):
    prep(tmp_path, ("lulu_001.gif",))
    d = default_categories()
    d["categories"]["idle"]["files"] = ["lulu_001.gif", "ghost.gif"]
    set_track(d, "ghost2.gif", "card")
    set_loop(d, "ghost3.gif", True)
    set_enabled(d, "ghost4.gif", False)
    assert missing_files(d, tmp_path) == ["ghost.gif", "ghost2.gif", "ghost3.gif", "ghost4.gif"]
