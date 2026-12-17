"""Positive-list snapshot into a new portable installation. Source is read-only."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path
from typing import Any

from .update_package import checked_stat, require, safe_directory, safe_name

_MAX_DATA = 1024 * 1024 * 1024
_MAX_ENTRIES = 20000
_MAX_JSON = 32 * 1024 * 1024
_FILE = re.compile(
    r"config/(?:mxu-MaaPetit|account_state|accounts/index|accounts/CN/[0-9]+"
    r"|fishing_stats/(?:default|CN/[0-9]+)|routes/[\w-]+|flick_calibration/[\w-]+"
    r"|extensions/(?:[\w.-]+/){0,4}[\w.-]+)\.json|logs/[^/]+\.(?:log|txt|zip)"
)
_TOP = "version lastActiveInstanceId presetInitialized nikkiPresetVersion interfaceTaskSnapshot newTaskNames customAccents globalOptionValues"
_SETTINGS = ("language theme accentColor backgroundOpacity confirmBeforeDelete multiAccountStats "
             "maxLogsPerInstance logRetentionDays logRetentionConfigured windowSize showOptionPreview "
             "interfaceMotionEnabled sidePanelExpanded connectionPanelExpanded screenshotPanelExpanded "
             "screenshotFrameRate rightPanelWidth rightPanelCollapsed setupVersion onboardingCompleted "
             "hdrCaptureMode hdrBrightness fishingOverlay hotkeys")
_INSTANCE = "id name controllerId resourceId controllerName resourceName"
_TASK = "id taskName customName enabled enabledByController optionValues expanded collapsedOptions personalFishing"
_FISHING = {"fishing_coastal", "fishing_inland_lake", "fishing_bazaar_bridge", "fishing_summit", "fishing_ring"}
_SECRET = re.compile(r"token|password|passwd|credential|secret|webhook|githubpat|apikey|authorization|cookie|privatekey|encrypted|cdk|command|script|program|(^|_)args$|url$|headers$", re.I)


def _scrub(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _scrub(x) for key, x in value.items()
                if isinstance(key, str) and not _SECRET.search(key) and key not in ("__proto__", "constructor", "prototype")}
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


def _select(item: dict[str, Any], keys: str) -> dict[str, Any]:
    return {key: _scrub(item[key]) for key in keys.split() if key in item}


def portable_config(data: dict[str, Any]) -> dict[str, Any]:
    """Exclude startup actions, network settings and notification consent. Never auto-run."""
    result = _select(data, _TOP)
    result["settings"] = _select(data.get("settings", {}), _SETTINGS)
    result["instances"] = []
    for instance in data.get("instances", []):
        row = _select(instance, _INSTANCE)
        row["tasks"] = [_select(task, _TASK) for task in instance.get("tasks", [])
                        if task.get("taskName") in _FISHING]
        row["schedulePolicies"] = [dict(_select(item, "id name weekdays times"), enabled=False)
                                   for item in instance.get("schedulePolicies", [])]
        result["instances"].append(row)
    return result


def _state(path: Path) -> tuple[int, int, int]:
    meta = checked_stat(path)
    require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "不支持特殊用户文件或硬链接")
    return meta.st_ino, meta.st_size, meta.st_mtime_ns


def _inventory(root: Path) -> dict[str, tuple[int, int, int]]:
    files: dict[str, tuple[int, int, int]] = {}
    total = 0
    entries = 0
    pending = [root / key for key in ("config", "logs") if os.path.lexists(root / key)]
    while pending:
        directory = pending.pop()
        safe_directory(directory)
        for path in directory.iterdir():
            entries += 1
            require(entries <= _MAX_ENTRIES, "用户数据文件过多，请使用手动更新")
            name = path.relative_to(root).as_posix()
            if stat.S_ISDIR(checked_stat(path).st_mode):
                if name in {"config/fishing_stats", "config/fishing_stats/CN", "config/accounts",
                            "config/accounts/CN", "config/routes", "config/flick_calibration",
                            "config/extensions"} or (name.startswith("config/extensions/") and name.count("/") < 6):
                    pending.append(path)
                continue
            if not _FILE.fullmatch(name):
                continue
            safe_name(name)
            info = _state(path)
            total += info[1]
            require(total <= _MAX_DATA and (not name.endswith(".json") or info[1] <= _MAX_JSON),
                    "需要迁移的数据过大，请改用手动下载")
            files[name] = info
    return files


def _allowed_pref(key: str) -> bool:
    return (len(key) <= 512 and (key.startswith(("fish-personal.4:", "fish.collapse.053:")) or key in {
        "personal.cooking.1", "fish.language.userSystem", "maapetit-fishing-profit-settings-v1",
        "personal.update.prefs.v1"}))


def snapshot(root: Path, payload: Path, prefs: dict[str, Any]) -> int:
    safe_directory(root)
    safe_directory(payload)
    files = _inventory(root)
    for name, info in files.items():
        source = root / name
        target = payload / name
        target.parent.mkdir(parents=True, exist_ok=True)
        safe_directory(target.parent)
        require(_state(source) == info, "用户资料发生变化，请重新安装")
        digest = hashlib.sha256()
        with source.open("rb") as src, target.open("xb") as out:
            if name.endswith(".json"):
                data = src.read(_MAX_JSON + 1)
                require(len(data) == info[1], "配置文件读取失败")
                obj = json.loads(data)
                if name == "config/mxu-MaaPetit.json":
                    data = json.dumps(portable_config(obj), ensure_ascii=False).encode()
                digest.update(data)
                out.write(data)
            else:
                size = 0
                while chunk := src.read(256 * 1024):
                    size += len(chunk)
                    require(size <= info[1], "日志仍在写入")
                    digest.update(chunk)
                    out.write(chunk)
                require(size == info[1], "日志读取不完整")
        with target.open("rb") as copied:
            require(hashlib.file_digest(copied, "sha256").digest() == digest.digest(), "迁移文件不完整")
    require(isinstance(prefs, dict) and all(_allowed_pref(k) and isinstance(v, str) for k, v in prefs.items()),
            "界面设置格式异常")
    if prefs:
        transfer = payload / "config/personal-update-transfer.json"
        transfer.parent.mkdir(exist_ok=True)
        data = json.dumps(prefs, ensure_ascii=False).encode()
        require(len(data) <= 2 * 1024 * 1024, "界面设置过大")
        with transfer.open("xb") as out:
            out.write(data)
    require(_inventory(root) == files, "用户数据变动，已取消安装")
    return len(files)
