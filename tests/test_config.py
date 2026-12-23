import json

from pet.config import DEFAULTS, get, load_config, save_config, validate


def test_defaults_match_spec():
    assert set(DEFAULTS) == {"version", "pet", "modules"}
    assert DEFAULTS["version"] == 6
    assert set(DEFAULTS["modules"]) == {
        "pomodoro",
        "health_reminder",
        "meal_reminder",
        "hourly_chime",
        "vitals",
        "economy",
    }
    assert DEFAULTS["modules"]["meal_reminder"]["times"] == ["12:30", "18:50"]
    assert DEFAULTS["pet"]["state_intervals"] == {
        "idle_to_move": 180,
        "idle_to_sleep": 1800,
    }
    assert DEFAULTS["pet"]["idle_move_chance"] == 0.4
    assert DEFAULTS["pet"]["birthday"] == "12-24"
    assert DEFAULTS["modules"]["health_reminder"]["enabled"] is True
    assert DEFAULTS["modules"]["pomodoro"]["enabled"] is False
    assert DEFAULTS["modules"]["vitals"]["enabled"] is True
    assert DEFAULTS["modules"]["economy"]["coins"] == 0


def test_vitals_and_coins_allow_zero_and_reject_out_of_range():
    """心情 / 活力 / 饱腹 / 噜噜币都允许 0（`_valid_scalar` 要求 > 0，故走 `_SPECIAL`）。"""
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["modules"]["vitals"].update({"mood": 0, "energy": 0, "satiety": 0})
    cfg["modules"]["economy"]["coins"] = 0
    out = validate(cfg)
    assert out["modules"]["vitals"]["mood"] == 0
    assert out["modules"]["vitals"]["energy"] == 0
    assert out["modules"]["vitals"]["satiety"] == 0
    assert out["modules"]["economy"]["coins"] == 0

    bad = json.loads(json.dumps(DEFAULTS))
    bad["modules"]["vitals"].update({"mood": 150, "energy": -5})
    bad["modules"]["economy"]["coins"] = -1
    out = validate(bad)
    assert out["modules"]["vitals"]["mood"] == 80
    assert out["modules"]["vitals"]["energy"] == 80
    assert out["modules"]["economy"]["coins"] == 0


def test_load_missing_returns_defaults(tmp_path):
    assert load_config(tmp_path / "c.json") == DEFAULTS


def test_load_corrupt_backs_up_and_returns_defaults(tmp_path):
    p = tmp_path / "c.json"; p.write_text("{ broken")
    assert load_config(p) == DEFAULTS and (tmp_path / "c.json.bad").exists()


def test_deep_merge_keeps_user_values_and_fills_gaps(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": 1, "pet": {"scale": 2.0}, "modules": {"pomodoro": {"focus_min": 50}}}))
    cfg = load_config(p)
    assert cfg["pet"]["scale"] == 2.0 and cfg["pet"]["always_on_top"] is True
    assert cfg["modules"]["pomodoro"]["focus_min"] == 50 and cfg["modules"]["pomodoro"]["break_min"] == 5


def test_validate_fixes_invalid_types_and_negatives():
    """Review Focus #3"""
    cfg = {"version": 1,
           "pet": {"scale": "big", "state_intervals": {"idle_to_wander": [30, 120], "idle_to_sleep": -5}},
           "modules": {"pomodoro": {"enabled": "yes", "focus_min": -3, "break_min": "x"},
                       "meal_reminder": {"times": "12:00"}, "health_reminder": {}, "hourly_chime": {}}}
    out = validate(cfg)
    assert out["pet"]["scale"] == DEFAULTS["pet"]["scale"]
    assert out["pet"]["state_intervals"]["idle_to_sleep"] == 1800
    assert out["modules"]["pomodoro"] == {"enabled": False, "focus_min": 25, "break_min": 5}
    assert out["modules"]["meal_reminder"]["times"] == ["12:30", "18:50"]


def test_validate_keeps_valid_values_and_rejects_bad_times():
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["modules"]["meal_reminder"]["times"] = ["08:00", "20:15"]
    assert validate(cfg)["modules"]["meal_reminder"]["times"] == ["08:00", "20:15"]
    cfg["modules"]["meal_reminder"]["times"] = ["25:99", "abc"]
    assert validate(cfg)["modules"]["meal_reminder"]["times"] == ["12:30", "18:50"]


def test_validate_does_not_mutate_input_and_keeps_unknown_keys():
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["modules"]["pomodoro"]["focus_min"] = -1
    cfg["pet"]["my_custom"] = 42
    out = validate(cfg)
    assert cfg["modules"]["pomodoro"]["focus_min"] == -1
    assert out["pet"]["my_custom"] == 42


def test_save_load_roundtrip_and_no_temp_left(tmp_path):
    p = tmp_path / "c.json"
    cfg = json.loads(json.dumps(DEFAULTS)); cfg["pet"]["scale"] = 1.5
    save_config(p, cfg)
    assert load_config(p)["pet"]["scale"] == 1.5
    assert [f.name for f in tmp_path.iterdir()] == ["c.json"]


def test_load_migrates_old_default_interval(tmp_path):
    """v1 的入睡时长跟着新默认值走，已移除的自动 walk 间隔不再保留。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": 1, "pet": {"state_intervals": {
        "idle_to_wander": [30, 120], "idle_to_sleep": 900}}}, ensure_ascii=False))
    cfg = load_config(p)
    assert "idle_to_wander" not in cfg["pet"]["state_intervals"]
    assert cfg["pet"]["state_intervals"]["idle_to_sleep"] == 1800
    assert cfg["version"] == DEFAULTS["version"]


def test_load_migration_drops_obsolete_wander_interval(tmp_path):
    """自动 walk 已移除：旧配置里用户调过的间隔也清掉，其他旧默认照常迁移。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": 1, "pet": {"state_intervals": {
        "idle_to_wander": [60, 300], "idle_to_sleep": 900}}}, ensure_ascii=False))
    cfg = load_config(p)
    assert "idle_to_wander" not in cfg["pet"]["state_intervals"]
    assert cfg["pet"]["state_intervals"]["idle_to_sleep"] == 1800
    assert cfg["version"] == DEFAULTS["version"]


def test_v2_migration_updates_default_sleep_but_keeps_custom_sleep(tmp_path):
    old = tmp_path / "old.json"
    old.write_text(json.dumps({"version": 2, "pet": {"state_intervals": {
        "idle_to_sleep": 900}}}, ensure_ascii=False))
    cfg = load_config(old)
    assert cfg["pet"]["state_intervals"]["idle_to_sleep"] == 1800
    assert cfg["pet"]["state_intervals"]["idle_to_move"] == 180
    assert cfg["pet"]["idle_move_chance"] == 0.4
    assert cfg["pet"]["birthday"] == "12-24"
    assert cfg["version"] == DEFAULTS["version"]

    custom = tmp_path / "custom.json"
    custom.write_text(json.dumps({"version": 2, "pet": {"state_intervals": {
        "idle_to_sleep": 1200}}}, ensure_ascii=False))
    assert load_config(custom)["pet"]["state_intervals"]["idle_to_sleep"] == 1200


def test_migration_runs_only_once(tmp_path):
    """已是当前版本的配置不再被迁移（一次性）：旧值原样保留、由用户自己负责。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": DEFAULTS["version"], "pet": {"state_intervals": {
        "idle_to_wander": [30, 120], "idle_to_sleep": 900}}}, ensure_ascii=False))
    cfg = load_config(p)
    assert cfg["pet"]["state_intervals"]["idle_to_wander"] == [30, 120]
    assert cfg["pet"]["state_intervals"]["idle_to_sleep"] == 900


def test_v3_migration_moves_old_default_birthday_without_resetting_progress(tmp_path):
    """v3 的旧默认生日跟到 12-24，同时不能动数值系统的本地进度。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({
        "version": 3,
        "pet": {"birthday": "12-23", "scale": 1.25},
        "modules": {
            "vitals": {"mood": 42.5, "energy": 33, "satiety": 21},
            "economy": {"coins": 123.5},
        },
    }, ensure_ascii=False))
    cfg = load_config(p)
    assert cfg["version"] == 6
    assert cfg["pet"]["birthday"] == "12-24"
    assert cfg["pet"]["scale"] == 1.25
    assert cfg["modules"]["vitals"]["mood"] == 42.5
    assert cfg["modules"]["vitals"]["energy"] == 33
    assert cfg["modules"]["vitals"]["satiety"] == 21
    assert cfg["modules"]["economy"]["coins"] == 123.5


def test_v3_migration_keeps_custom_birthday(tmp_path):
    """v3 里用户自己改过的生日不能被新默认值覆盖。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": 3, "pet": {"birthday": "01-01"}}))
    cfg = load_config(p)
    assert cfg["version"] == 6
    assert cfg["pet"]["birthday"] == "01-01"


def test_v4_keeps_birthday_explicitly_set_to_old_default(tmp_path):
    """升级只跑一次：v4 里手动保留 12-23 时不再被迁移。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": 4, "pet": {"birthday": "12-23"}}))
    assert load_config(p)["pet"]["birthday"] == "12-23"


def test_v4_migration_updates_old_default_meal_times(tmp_path):
    """v4 仍停留在旧默认吃饭时刻的配置，升到 v5 时跟着新默认值走。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({
        "version": 4,
        "pet": {"birthday": "12-23"},
        "modules": {"meal_reminder": {"times": ["12:00", "18:30"]}},
    }, ensure_ascii=False))
    cfg = load_config(p)
    assert cfg["version"] == 6
    assert cfg["modules"]["meal_reminder"]["times"] == ["12:30", "18:50"]
    # 上一版的生日迁移不因版本再次升级而重复执行。
    assert cfg["pet"]["birthday"] == "12-23"


def test_v4_migration_keeps_custom_meal_times(tmp_path):
    """v4 → v5 只改旧默认时刻，用户自己设置的吃饭提醒时间保留。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({
        "version": 4,
        "modules": {"meal_reminder": {"times": ["08:00", "20:15"]}},
    }, ensure_ascii=False))
    cfg = load_config(p)
    assert cfg["version"] == 6
    assert cfg["modules"]["meal_reminder"]["times"] == ["08:00", "20:15"]


def test_v5_migration_updates_old_default_idle_move_chance(tmp_path):
    """v5 仍停留在旧默认 100% 的自动横穿概率，升到 v6 时跟随新默认 40%。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({
        "version": 5,
        "pet": {"idle_move_chance": 1.0, "state_intervals": {"idle_to_move": 180}},
    }))
    cfg = load_config(p)
    assert cfg["version"] == 6
    assert cfg["pet"]["idle_move_chance"] == 0.4
    assert cfg["pet"]["state_intervals"]["idle_to_move"] == 180


def test_idle_move_chance_migration_keeps_custom_and_is_one_shot(tmp_path):
    """自定义概率不被迁移覆盖；已是 v6 时显式保留 100% 也不重复迁移。"""
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"version": 5, "pet": {"idle_move_chance": 0.25}}))
    cfg = load_config(p)
    assert cfg["version"] == 6
    assert cfg["pet"]["idle_move_chance"] == 0.25

    p.write_text(json.dumps({"version": 6, "pet": {"idle_move_chance": 1.0}}))
    assert load_config(p)["pet"]["idle_move_chance"] == 1.0


def test_configurable_move_and_sleep_intervals_and_chance():
    cfg = json.loads(json.dumps(DEFAULTS))
    cfg["pet"]["state_intervals"].update({"idle_to_move": 7, "idle_to_sleep": 42})
    cfg["pet"]["idle_move_chance"] = 0
    out = validate(cfg)
    assert out["pet"]["state_intervals"]["idle_to_move"] == 7
    assert out["pet"]["state_intervals"]["idle_to_sleep"] == 42
    assert out["pet"]["idle_move_chance"] == 0

    for value, expected in ((0, 0), (0.25, 0.25), (1, 1), (1.0, 1.0)):
        cfg = json.loads(json.dumps(DEFAULTS))
        cfg["pet"]["idle_move_chance"] = value
        assert validate(cfg)["pet"]["idle_move_chance"] == expected
    for bad in (-0.01, 1.01, True, "1", None):
        cfg = json.loads(json.dumps(DEFAULTS))
        cfg["pet"]["idle_move_chance"] = bad
        assert validate(cfg)["pet"]["idle_move_chance"] == 0.4

    for bad in (0, -1, 1.5, "180", True):
        cfg = json.loads(json.dumps(DEFAULTS))
        cfg["pet"]["state_intervals"]["idle_to_move"] = bad
        assert validate(cfg)["pet"]["state_intervals"]["idle_to_move"] == 180


def test_configurable_birthday_accepts_real_month_days_only():
    for value in ("01-01", "02-29", "12-31"):
        cfg = json.loads(json.dumps(DEFAULTS))
        cfg["pet"]["birthday"] = value
        assert validate(cfg)["pet"]["birthday"] == value
    for bad in ("02-30", "13-01", "00-10", "1-2", "12/23", "1223", "", 1223, None):
        cfg = json.loads(json.dumps(DEFAULTS))
        cfg["pet"]["birthday"] = bad
        assert validate(cfg)["pet"]["birthday"] == "12-24"


def test_get_dotted():
    assert get(DEFAULTS, "modules.pomodoro.focus_min") == 25
    assert get(DEFAULTS, "modules.nope.x", "fallback") == "fallback"
