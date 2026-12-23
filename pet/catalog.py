"""分类索引与素材回退链（无 Qt 依赖）。

`categories.json` 的结构::

    {
      "version": 4,
      "categories": {"idle": {"files": [...], "track": "auto"}, ..., "unassigned": {...}},
      "tracks": {"lulu_001.gif": "transparent"},
      "loops": {"lulu_001.gif": true},
      "enabled": {"lulu_002.gif": false}
    }

`categories[cat]["track"]` 是该分类的聚合轨道（分类内文件轨道一致时为其值，混杂时为
"auto"）；`tracks` 保存每个文件的实测轨道，供按轨挑选素材。
`loops` 保存每个文件是否可循环：`false` 表示该素材只能播一次，播完即报「播完」。
`enabled` 保存每个文件是否启用：`false` 表示它既不参与播放、打包时也被跳过（缺省视为启用）。
"""

from __future__ import annotations

import json
import os
import random
from collections.abc import Iterable
from pathlib import Path

# 数值低于阈值时循环展示的待机分类（行为机与数值模块共用）。
VITAL_IDLE_CATEGORIES: tuple[str, ...] = ("unhappy-idle", "tired-idle", "hungry-idle")

CATEGORIES: tuple[str, ...] = (
    "idle",
    "walk",
    "stroll",
    "sleep",
    "eat",
    "drink",
    "happy",
    "angry",
    "showup",
    "awake",
    "move-left",
    "move-right",
    "think",
    "sport",
    "anxious",
    # 下面这些分类都有各自的触发点（见 assets/assign_scenes.csv 的场景总表）。
    "confuse",
    "hamburger",
    "watermelon",
    "bricklay",
    "unhappy-idle",
    "tired-idle",
    "hungry-idle",
    "shit",
    "music",
    "sleep1",
    "sleep2",
    "work",
    "bubble",
    "birthday",
    "sing",
    "christmas",
)
UNASSIGNED = "unassigned"
VERSION = 4

# 回退链：找不到目标分类时逐级降级，最后落到 unassigned
FALLBACK: dict[str, tuple[str, ...]] = {name: (name, "idle", UNASSIGNED) for name in CATEGORIES}
# 散步和带方向感的横穿不回退：只认各自素材，缺失时调用方直接放弃，免得原地打转。
FALLBACK["stroll"] = ("stroll",)
FALLBACK["drink"] = ("drink", "eat", "idle", UNASSIGNED)
FALLBACK["move-left"] = ("move-left",)
FALLBACK["move-right"] = ("move-right",)
FALLBACK["anxious"] = ("anxious", "angry", "idle", UNASSIGNED)
FALLBACK[UNASSIGNED] = (UNASSIGNED,)


def default_categories() -> dict:
    """返回空的分类索引结构。"""
    categories = {name: {"files": [], "track": "auto"} for name in CATEGORIES}
    categories[UNASSIGNED] = {"files": [], "track": "auto"}
    return {"version": VERSION, "categories": categories, "tracks": {}, "loops": {}, "enabled": {}}


def _is_valid(data: object) -> bool:
    if not isinstance(data, dict):
        return False
    categories = data.get("categories")
    if not isinstance(categories, dict):
        return False
    for entry in categories.values():
        if not isinstance(entry, dict) or not isinstance(entry.get("files"), list):
            return False
    tracks = data.get("tracks", {})
    loops = data.get("loops", {})
    enabled = data.get("enabled", {})
    return isinstance(tracks, dict) and isinstance(loops, dict) and isinstance(enabled, dict)


def load_categories(path: Path) -> dict:
    """读取分类索引；文件缺失、损坏或结构不符时返回默认结构（并补齐缺失分类）。"""
    path = Path(path)
    try:
        with open(path, encoding="utf-8") as fp:
            data = json.load(fp)
    except (OSError, ValueError, TypeError):
        return default_categories()
    if not _is_valid(data):
        return default_categories()

    merged = default_categories()
    merged["tracks"].update({k: v for k, v in data.get("tracks", {}).items() if isinstance(v, str)})
    merged["loops"].update({k: v for k, v in data.get("loops", {}).items() if isinstance(v, bool)})
    merged["enabled"].update(
        {k: v for k, v in data.get("enabled", {}).items() if isinstance(v, bool)}
    )
    for name, entry in data["categories"].items():
        if name == "move":
            continue  # 旧版笼统的走动分类已拆成 move-left / move-right
        target = merged["categories"].setdefault(name, {"files": [], "track": "auto"})
        target["files"] = list(entry["files"])
        track = entry.get("track")
        target["track"] = track if isinstance(track, str) else "auto"
    return merged


def save_categories(path: Path, data: dict) -> None:
    """原子写入分类索引（先写临时文件再替换）。"""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def existing_files(names: list[str], processed_dir: Path) -> list[str]:
    """按原顺序过滤掉磁盘上不存在的文件名，并去重。"""
    processed_dir = Path(processed_dir)
    out: list[str] = []
    for name in names:
        if name in out:
            continue
        if (processed_dir / name).is_file():
            out.append(name)
    return out


def track_of(data: dict, name: str) -> str:
    """取文件的实测轨道；无记录时返回 "auto"。"""
    return data.get("tracks", {}).get(name, "auto")


def _refresh_track(data: dict, category: str) -> None:
    """重算某分类的聚合轨道：分类内文件轨道一致时取其值，混杂或为空时记 "auto"。"""
    entry = data.get("categories", {}).get(category)
    if entry is None:
        return
    tracks = data.get("tracks", {})
    kinds = {tracks.get(name, "auto") for name in entry.get("files") or []}
    entry["track"] = kinds.pop() if len(kinds) == 1 else "auto"


def set_track(data: dict, name: str, track: str) -> None:
    """记录文件轨道，并刷新其所属分类的聚合轨道。"""
    data.setdefault("tracks", {})[name] = track
    for category, entry in (data.get("categories") or {}).items():
        if name in (entry.get("files") or []):
            _refresh_track(data, category)


def detach_file(data: dict, name: str) -> None:
    """把素材从所有分类里摘出来（保留它的轨道与循环记录）。"""
    for category, entry in (data.get("categories") or {}).items():
        files = entry.get("files") or []
        if name in files:
            entry["files"] = [f for f in files if f != name]
            _refresh_track(data, category)


def assign_file(data: dict, name: str, category: str | Iterable[str]) -> None:
    """把素材归到指定分类（可给多个）；先摘出原分类，避免同一张图莫名挂在多处。"""
    wanted = [category] if isinstance(category, str) else list(category)
    detach_file(data, name)
    for target in wanted:
        entry = data.setdefault("categories", {}).setdefault(
            target, {"files": [], "track": "auto"}
        )
        if name not in entry["files"]:
            entry["files"].append(name)
        _refresh_track(data, target)


def forget_file(data: dict, name: str) -> None:
    """彻底忘掉一个素材：分类归属、轨道、循环、启用记录一并摘掉。"""
    detach_file(data, name)
    data.setdefault("tracks", {}).pop(name, None)
    data.setdefault("loops", {}).pop(name, None)
    data.setdefault("enabled", {}).pop(name, None)


def missing_files(data: dict, processed_dir: Path) -> list[str]:
    """列出索引里引用过、但磁盘上已不存在的文件名（悬空引用）。"""
    processed_dir = Path(processed_dir)
    names: set[str] = set()
    for entry in (data.get("categories") or {}).values():
        names.update(entry.get("files") or [])
    names.update(data.get("tracks") or {})
    names.update(data.get("loops") or {})
    names.update(data.get("enabled") or {})
    return sorted(name for name in names if not (processed_dir / name).is_file())


def loops_of(data: dict, name: str) -> bool:
    """取素材是否可循环；无记录（或记录不是布尔）时视为可循环。"""
    value = data.get("loops", {}).get(name)
    return value if isinstance(value, bool) else True


def set_loop(data: dict, name: str, loopable: bool) -> None:
    """记录素材是否可循环；`False` 表示它只能播一次。"""
    data.setdefault("loops", {})[name] = bool(loopable)


def enabled_of(data: dict, name: str) -> bool:
    """取素材是否启用；无记录（或记录不是布尔）时视为启用。"""
    value = data.get("enabled", {}).get(name)
    return value if isinstance(value, bool) else True


def set_enabled(data: dict, name: str, enabled: bool) -> None:
    """记录素材是否启用；`False` 表示不播放、打包时也不带它。"""
    data.setdefault("enabled", {})[name] = bool(enabled)


def add_unassigned(data: dict, names: list[str], tracks: dict[str, str]) -> None:
    """把新素材登记到 unassigned（去重），并记录各自轨道。"""
    entry = data.setdefault("categories", {}).setdefault(
        UNASSIGNED, {"files": [], "track": "auto"}
    )
    for name in names:
        if name not in entry["files"]:
            entry["files"].append(name)
    for name in names:
        if name in tracks:
            set_track(data, name, tracks[name])


def _filter_track(data: dict, names: list[str], track: str | None) -> list[str]:
    if track is None:
        return names
    matched = []
    for name in names:
        actual = track_of(data, name)
        # 没有轨道记录的旧素材按透明轨渲染，优先选透明轨时也作为候选。
        if actual == track or (track == "transparent" and actual == "auto"):
            matched.append(name)
    return matched or names  # 符合轨道的为空时忽略轨道条件，宁可有素材


def _catalog_is_empty(data: dict) -> bool:
    return not any(entry.get("files") for entry in data.get("categories", {}).values())


def _playable(data: dict, names: list[str]) -> list[str]:
    """过滤掉被标为不启用的素材（它们不参与播放）。"""
    return [name for name in names if enabled_of(data, name)]


def pick(
    data: dict,
    category: str,
    processed_dir: Path,
    track: str | None = None,
    rng: random.Random | None = None,
    preferred: str | None = None,
) -> Path | None:
    """沿回退链选一个已存在且启用的素材；全链为空返回 None。

    索引整体为空（如 categories.json 丢失）时退化为扫描 processed_dir 兜底。
    `preferred` 是上次实际选中的文件名：仅当它仍在当前回退链与轨道的候选中才复用，
    否则照旧随机挑选。
    """
    processed_dir = Path(processed_dir)
    rng = rng or random.Random()
    categories = data.get("categories", {})

    def _choose(candidates: Iterable[str]) -> Path:
        if preferred in candidates:
            return processed_dir / preferred
        return processed_dir / rng.choice(sorted(candidates))

    for name in FALLBACK.get(category, (category, "idle", UNASSIGNED)):
        entry = categories.get(name) or {}
        candidates = existing_files(list(entry.get("files") or []), processed_dir)
        candidates = _playable(data, _filter_track(data, candidates, track))
        if candidates:
            return _choose(candidates)

    if _catalog_is_empty(data):
        candidates = _filter_track(
            data, sorted(p.name for p in processed_dir.glob("*.gif")), track
        )
        candidates = _playable(data, candidates)
        if candidates:
            return _choose(candidates)
    return None
