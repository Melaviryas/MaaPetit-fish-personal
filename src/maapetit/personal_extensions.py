"""Local, declarative extension manager. No imports, paths or executable content from a package.

Registry changes are serialized by the desktop's storage-maintenance lock, and checked
against the revision the user saw. Nothing is extracted; the only installed representation
is validated JSON, revalidated before use on every operation.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import stat
import struct
import tempfile
import zipfile
import zlib
from pathlib import Path
from typing import Any

from .personal_update import version_key
from .update_package import checked_stat, require, safe_directory

_JSON = dict[str, Any]
MAX_ZIP = 16 * 1024
MAX_REGISTRY = 128 * 1024
MAX_APPS = 64
_STALE = "扩展状态已变化，请刷新后再试"
_INVALID = "扩展清单无效、格式不受支持或含有额外权限"
_BAD_DATA = "扩展数据格式不正确，未覆盖原有数据"
_FIELDS = {"schema", "id", "name", "version", "source", "minHost", "maxHost", "action"}
_RESERVED = {"自动流", "自动做菜", "测试与日志", "常驻辅助", "统计", "设置", "扩展功能", "文档中心",
             "钓鱼", "扩展管理", "更新", "main", "settings", "cook", "assist", "statistics",
             "extensions", "testlogs", "autocooking", "extension", "update", "docs"}
# Host capability registry: never dispatch by module/function names from JSON.
_ACTION = "npk-v1"


def _pairs(pairs: list[tuple[str, Any]]) -> _JSON:
    result: _JSON = {}
    for k, v in pairs:
        require(k not in result, "拒绝重复的 JSON 字段")
        result[k] = v
    return result


def _decode(raw: bytes) -> _JSON:
    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("JSON 内容损坏或不是 UTF-8") from None
    require(isinstance(value, dict), _INVALID)
    return value


def _manifest(m: _JSON) -> _JSON:
    require(isinstance(m, dict) and set(m) == _FIELDS and type(m["schema"]) is int and m["schema"] == 1
            and all(isinstance(m[k], str) for k in _FIELDS - {"schema"}), _INVALID)
    require(m["action"] == _ACTION, "未知扩展能力，禁止执行脚本、联网或控制游戏")
    require(bool(re.fullmatch(r"ext\.[a-z][a-z0-9-]{1,31}", m["id"])), "扩展 ID 无效")
    require(bool(re.fullmatch(r"[\u3400-\u9fffA-Za-z0-9][\u3400-\u9fffA-Za-z0-9 ·_-]{0,23}", m["name"]))
            and m["name"].strip() == m["name"] and _name(m) not in _RESERVED, "扩展名称无效或占用内置入口")
    require(bool(re.fullmatch(r"[a-zA-Z0-9_-]{1,40}/[a-zA-Z0-9_-]{1,60}@[a-zA-Z0-9][a-zA-Z0-9._-]{0,39}",
                              m["source"])), "来源须为作者/仓库@版本")
    version_key(m["version"])
    require(version_key(m["minHost"]) <= version_key(m["maxHost"]), "适用版本范围无效")
    return m


def _name(m: _JSON) -> str:
    return re.sub(r"[ ·_-]", "", m["name"]).casefold()


def _data(data: Any) -> None:
    # Fixed 10 material categories × four quality levels. No arbitrary keys or text.
    if data is None:
        return
    require(isinstance(data, dict) and set(data) == {"level", "counts"}
            and type(data["level"]) is int and 1 <= data["level"] <= 12
            and isinstance(data["counts"], list) and len(data["counts"]) == 40
            and all(type(n) is int and 0 <= n <= 50 for n in data["counts"])
            and sum(data["counts"]) <= 50, _BAD_DATA)


def _package(raw: bytes) -> _JSON:
    # Exactly one bounded, ordinary, single-disk member. No ZIP64, stub, extra
    # fields, encryption, hidden trailing payload, aliases, links or duplicate entries.
    invalid = "仅接受根目录只含 manifest.json 的标准扩展 ZIP（不超过 16 KB）"
    require(120 <= len(raw) <= MAX_ZIP and raw.startswith(b"PK\x03\x04"), invalid)
    magic, disk, start, count, total, size, offset, comment = struct.unpack("<4s4H2IH", raw[-22:])
    require(magic == b"PK\x05\x06" and disk == start == comment == 0 and count == total == 1
            and size == 46 + len("manifest.json") and offset + size == len(raw) - 22, invalid)
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            require(len(z.filelist) == 1, invalid)
            info = z.filelist[0]
            require(info.orig_filename == info.filename == "manifest.json" and not info.extra and not info.comment
                    and not info.volume and info.header_offset == 0 and info.flag_bits in (0, 0x800)
                    and stat.S_IFMT(info.external_attr >> 16) in (0, stat.S_IFREG)
                    and not info.external_attr & 0x418 and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                    and 0 < info.file_size <= 4096 and 30 + len(info.filename) + info.compress_size == offset
                    and raw[4:30] == raw[offset + 6:offset + 32], invalid)
            content = z.read(info)
            require(len(content) == info.file_size, invalid)
    except (zipfile.BadZipFile, RuntimeError, UnicodeError, EOFError, struct.error, zlib.error):
        raise ValueError(invalid) from None
    return _manifest(_decode(content))


def _compatible(m: _JSON, current: str) -> bool:
    return version_key(m["minHost"]) <= version_key(current) <= version_key(m["maxHost"])


def _validate(registry: _JSON) -> None:
    require(set(registry) == {"schema", "generation", "items"} and type(registry["schema"]) is int
            and registry["schema"] == 1 and type(registry["generation"]) is int and registry["generation"] >= 0
            and isinstance(registry["items"], dict) and len(registry["items"]) <= MAX_APPS, _BAD_DATA)
    names: set[str] = set()
    for key, item in registry["items"].items():
        require(isinstance(item, dict) and set(item) == {"manifest", "enabled", "installed", "data"}
                and type(item["enabled"]) is bool and type(item["installed"]) is bool
                and (item["installed"] or not item["enabled"]), _BAD_DATA)
        m = _manifest(item["manifest"])
        require(m["id"] == key, _BAD_DATA)
        if item["installed"]:
            require(_name(m) not in names, "已有同名扩展入口")
            names.add(_name(m))
        _data(item["data"])


def _storage(root: Path, *, create: bool = False) -> Path:
    safe_directory(root)
    for directory in (root / "config", root / "config/extensions"):
        if create:
            directory.mkdir(exist_ok=True)
        if os.path.lexists(directory):
            safe_directory(directory)
    path = root / "config/extensions/registry.json"
    if os.path.lexists(path):
        meta = checked_stat(path)
        require(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1 and meta.st_size <= MAX_REGISTRY, _BAD_DATA)
    return path


def _read(root: Path) -> tuple[_JSON, str]:
    path = _storage(root)
    if not os.path.lexists(path):
        return {"schema": 1, "generation": 0, "items": {}}, hashlib.sha256(b"").hexdigest()
    with path.open("rb") as f:
        raw = f.read(MAX_REGISTRY + 1)
    require(len(raw) <= MAX_REGISTRY, _BAD_DATA)
    registry = _decode(raw)
    _validate(registry)
    return registry, hashlib.sha256(raw).hexdigest()


def _write(root: Path, registry: _JSON, revision: str) -> str:
    _validate(registry)
    registry["generation"] += 1
    raw = json.dumps(registry, separators=(",", ":"), ensure_ascii=False).encode()
    require(len(raw) <= MAX_REGISTRY, "扩展记录过多，请先备份并检查")
    path = _storage(root, create=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".extension-", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(raw)
            f.flush()
            os.fsync(f.fileno())
        require(_read(root)[1] == revision, _STALE)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            _storage(root)
            Path(tmp).unlink(missing_ok=True)
    return hashlib.sha256(raw).hexdigest()


def _view(registry: _JSON, current: str, revision: str) -> _JSON:
    rows = []
    for item in registry["items"].values():
        if not item["installed"]:
            continue
        m = item["manifest"]
        ok = _compatible(m, current)
        rows.append({"manifest": m, "enabled": ok and item["enabled"], "data": item["data"],
                     "reason": "" if ok else f"当前 v{current} 不兼容，已停用。请导入兼容版本。"})
    return {"revision": revision, "items": rows}


def _preview(items: _JSON, current: str, action: _JSON, revision: str) -> _JSON:
    values = action["archive"]
    require(isinstance(values, list) and len(values) <= MAX_ZIP
            and all(type(n) is int and 0 <= n <= 255 for n in values), "ZIP 必须是本地小文件")
    raw = bytes(values)
    m = _package(raw)
    old = items.get(m["id"])
    kind = "install"
    if old:
        prior = old["manifest"]
        require(prior["source"] == m["source"] and prior["action"] == m["action"],
                "ID 已绑定其他来源或能力，禁止替换")
        previous, target = version_key(prior["version"]), version_key(m["version"])
        require(target > previous or (target == previous and not old["installed"] and m == prior),
                "不允许重复安装、降级或同版本替换")
        kind = "upgrade" if old["installed"] else "restore"
    else:
        require(len(items) < MAX_APPS, "已达到扩展 ID 上限（64）")
    require(not any(k != m["id"] and row["installed"] and _name(row["manifest"]) == _name(m)
                    for k, row in items.items()), "已有同名扩展入口")
    return {"manifest": m, "revision": revision, "token": hashlib.sha256(raw).hexdigest(),
            "kind": kind, "previous": old["manifest"]["version"] if old else None,
            "restoreData": bool(old and old["data"] is not None),
            "enabled": (old["enabled"] and _compatible(old["manifest"], current))
            if old and old["installed"] else True,
            "reason": "" if _compatible(m, current) else f"当前版本 v{current} 不兼容，不能安装"}


def manage(root: Path, current: str, action: _JSON) -> _JSON:
    registry, revision = _read(root)
    items = registry["items"]
    operation = action["type"]
    if operation == "list":
        return _view(registry, current, revision)
    if operation == "preview":
        return _preview(items, current, action, revision)
    require(action["revision"] == revision, _STALE)
    if operation == "install":
        preview = _preview(items, current, action, revision)
        require(not preview["reason"] and action["token"] == preview["token"], "预览已失效或版本不兼容")
        m = preview["manifest"]
        old = items.get(m["id"])
        items[m["id"]] = {"manifest": m, "enabled": preview["enabled"], "installed": True,
                          "data": old["data"] if old else None}
    else:
        item = items.get(action["id"])
        require(bool(item), _STALE)
        assert item
        if operation == "erase":
            # The desktop permits this operation only after opting in on the uninstall dialog
            # and then explicitly approving a second, ID- and revision-bound confirmation.
            require(not item["installed"] and item["data"] is not None, _STALE)
            item["data"] = None
        else:
            require(item["installed"], _STALE)
            if operation == "uninstall":
                item.update(installed=False, enabled=False)
            else:
                require(_compatible(item["manifest"], current), "版本不兼容，请先升级扩展")
                if operation == "enable":
                    require(type(action["enabled"]) is bool, _BAD_DATA)
                    item["enabled"] = action["enabled"]
                elif operation == "save":
                    require(item["enabled"] and action["data"] is not None, _BAD_DATA)
                    _data(action["data"])
                    item["data"] = action["data"]
                else:
                    raise ValueError("不支持的扩展操作")
    return _view(registry, current, _write(root, registry, revision))
