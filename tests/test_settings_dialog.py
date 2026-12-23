import copy
from PyQt5.QtWidgets import QCheckBox
from ui.settings_dialog import SettingsDialog
from pet.config import DEFAULTS


def test_widgets_initialised_from_config(qapp):
    d = SettingsDialog(copy.deepcopy(DEFAULTS))
    assert d.values()["pet"]["scale"] == DEFAULTS["pet"]["scale"]
    assert d.values()["modules"]["pomodoro"]["focus_min"] == 25
    assert d.values()["modules"]["meal_reminder"]["times"] == ["12:30", "18:50"]


def test_editing_values_roundtrips(qapp):
    cfg = copy.deepcopy(DEFAULTS)
    d = SettingsDialog(cfg)
    d.set_field("pet.scale", 1.5)
    d.set_field("modules.pomodoro.focus_min", 50)
    d.set_field("modules.meal_reminder.times", ["08:00", "20:00"])
    out = d.values()
    assert out["pet"]["scale"] == 1.5
    assert out["modules"]["pomodoro"]["focus_min"] == 50
    assert out["modules"]["meal_reminder"]["times"] == ["08:00", "20:00"]


def test_invalid_scale_is_rejected_on_accept(qapp):
    d = SettingsDialog(copy.deepcopy(DEFAULTS))
    d.set_field("pet.scale", 9.9)
    assert d.accept() is False
    assert d.error_text != ""


def test_valid_accept_emits_signal_with_validated_config(qapp):
    d = SettingsDialog(copy.deepcopy(DEFAULTS))
    got = []
    d.config_saved.connect(got.append)
    d.set_field("modules.hourly_chime.enabled", True)
    assert d.accept() is True
    assert got[0]["modules"]["hourly_chime"]["enabled"] is True


def test_input_config_is_not_mutated(qapp):
    cfg = copy.deepcopy(DEFAULTS)
    d = SettingsDialog(cfg)
    d.set_field("pet.scale", 1.8)
    d.values()
    assert cfg["pet"]["scale"] == DEFAULTS["pet"]["scale"]


def test_idle_move_and_sleep_intervals_stay_config_only(qapp):
    """横穿与入睡的间隔可从 config.json 调，但不出现在设置面板。"""
    cfg = copy.deepcopy(DEFAULTS)
    cfg["pet"]["idle_move_chance"] = 0.25
    cfg["pet"]["state_intervals"]["idle_to_move"] = 45
    cfg["pet"]["state_intervals"]["idle_to_sleep"] = 2400
    d = SettingsDialog(cfg)
    assert {"pet.idle_move_chance", "pet.state_intervals.idle_to_move",
            "pet.state_intervals.idle_to_sleep"}.isdisjoint(d._setters)

    d.set_field("pet.scale", 1.5)
    assert d.accept() is True
    out = d.values()
    assert out["pet"]["scale"] == 1.5
    assert out["pet"]["idle_move_chance"] == 0.25
    assert out["pet"]["state_intervals"]["idle_to_move"] == 45
    assert out["pet"]["state_intervals"]["idle_to_sleep"] == 2400


def test_autostart_is_visible_in_settings_and_roundtrips(qapp):
    """开机自启只保留在设置面板，勾选保存后应写回配置。"""
    d = SettingsDialog(copy.deepcopy(DEFAULTS))
    form = d._pet_page.layout()
    boxes = {}
    for box in d._pet_page.findChildren(QCheckBox):
        label = form.labelForField(box)
        if label is not None:
            boxes[label.text()] = box
    assert "开机自启" in boxes
    assert boxes["开机自启"].isChecked() is False

    got = []
    d.config_saved.connect(got.append)
    boxes["开机自启"].setChecked(True)
    assert d.accept() is True
    assert got[0]["autostart"] is True
