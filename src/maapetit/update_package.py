"""Fail-closed reader for the Windows x64 portable ZIP produced by scripts/release.py."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import struct
import unicodedata
import zipfile
from pathlib import Path

GITHUB = "https://github.com/Melaviryas/MaaPetit-fish-personal"
PROJECT = "MaaPetit-fish-personal"
MANIFEST = "integrity-manifest.json"
ROOT_FILES = {"MaaPetit.exe", "maapetitd.exe", "LICENSE", "README.md", "README.en.md",
              "THIRD_PARTY_NOTICES.md", "CHANGELOG.md", "interface.json", "runtime-manifest.json", MANIFEST}
ROOT_DIRS = {"resource", "ai", "docs", "options", "tasks", "maafw", "python", "licenses"}
REQUIRED = {"maafw/integrity.json", "python/python.exe", "python/pythonw.exe",
            "python/Lib/site-packages/maapetit/personal_update.py",
            "python/Lib/site-packages/maapetit/update_package.py",
            "python/Lib/site-packages/maapetit/update_data.py"}
DEVICE = re.compile(r"(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|(?:LPT|COM)[0-9])")
MAX_FILES = 12000
MAX_TOTAL = 1536 * 1024 * 1024


def require(test: bool, detail: str) -> None:
    if not test:
        raise ValueError(detail)


def checked_stat(path: Path) -> os.stat_result:
    info = path.lstat()
    require(not stat.S_ISLNK(info.st_mode) and not getattr(info, "st_file_attributes", 0) & 0x400,
            "检测到链接或重解析点，安装已取消")
    return info


def safe_directory(path: Path) -> None:
    require(stat.S_ISDIR(checked_stat(path).st_mode), "安装路径不是普通目录")


def safe_name(path: str) -> None:
    require(0 < len(path) <= 220 and not re.search(r'[\x00-\x1f\x7f<>:"\\|?*~]', path), "非法文件名")
    for name in path.split("/"):
        base = unicodedata.normalize("NFKC", name).split(".", 1)[0].rstrip(" ").upper()
        require(bool(name) and not name.endswith((" ", ".")) and not DEVICE.fullmatch(base),
                "便携包中包含非法路径")


def _header(archive: Path) -> None:
    # Reject ZIP64, multi-disk, prepended launchers and huge index allocation before ZipFile.
    with archive.open("rb") as src:
        require(src.read(4) == b"PK\x03\x04", "不是便携 ZIP")
        src.seek(-22, os.SEEK_END)
        end = src.tell()
        magic, disk, start, count, total, size, offset, comment = struct.unpack("<4s4H2IH", src.read())
        require(magic == b"PK\x05\x06" and disk == start == comment == 0 and count == total
                and 0 < total <= MAX_FILES and 0 < size <= 8 * 1024**2 and size + offset == end,
                "不支持的 ZIP 索引或文件数量超限")


def _index(z: zipfile.ZipFile, version: str) -> set[str]:
    names: set[str] = set()
    folded: set[str] = set()
    size = 0
    roots = ROOT_FILES | {f"ver{version}.txt"}
    require(0 < len(z.filelist) <= MAX_FILES, "包内文件数量超限")
    for info in z.infolist():
        name = info.orig_filename
        safe_name(name)
        root, _, sub = name.partition("/")
        require(name == info.filename and (root in ROOT_DIRS if sub else root in roots),
                "包内目录与个人版不符")
        key = unicodedata.normalize("NFKC", name).casefold()
        require(key not in folded, "包内路径重复")
        folded.add(key)
        names.add(name)
        mode = stat.S_IFMT(info.external_attr >> 16)
        require(mode in (0, stat.S_IFREG) and not info.external_attr & 0x410
                and not info.flag_bits & 1 and info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED),
                "拒绝链接、目录、加密或特殊文件")
        size += info.file_size
        require(info.file_size <= 256 * 1024**2 and size <= MAX_TOTAL
                and info.file_size <= 200 * max(1, info.compress_size), "解压大小或比例超限")
    require(roots | REQUIRED <= names, "便携包不完整")
    require(z.getinfo(MANIFEST).file_size <= 16 * 1024**2
            and z.getinfo("interface.json").file_size <= 1024**2, "项目清单过大")
    return names


def extract(archive: Path, destination: Path, version: str, commit: str | None) -> None:
    """Extract only into a *new*, private sibling stage. No ZIP attributes are applied."""
    _header(archive)
    with zipfile.ZipFile(archive) as z:
        names = _index(z, version)
        manifest = json.loads(z.read(MANIFEST))
        require(manifest["version"] == version and manifest["platform"] == "windows-x86_64"
                and manifest["schema_version"] == 1 and manifest["hash_alg"] == "sha256"
                and manifest["symlinks"] == {}, "清单平台或版本不匹配")
        if commit:
            require(manifest["commit"] in {commit, commit[:12]}, "提交与发布页不匹配")
        pi = json.loads(z.read("interface.json"))
        require(pi["version"] == version and pi["github"] == GITHUB and pi["name"] == "MaaPetit",
                "与个人版版本或仓库不符")
        first, second = manifest["tier1"], manifest["tier2"]
        require(isinstance(first, dict) and isinstance(second, dict)
                and set(first).isdisjoint(second) and set(first) | set(second) == names - {MANIFEST},
                "清单与文件列表不一致")
        inventory = {**first, **second}
        destination.mkdir()
        safe_directory(destination)
        for info in z.infolist():
            path = destination
            for component in info.filename.split("/")[:-1]:
                path = path / component
                path.mkdir(exist_ok=True)
                safe_directory(path)
            path = destination / info.filename
            with z.open(info) as src, path.open("xb") as out:
                digest = hashlib.sha256()
                size = 0
                while data := src.read(256 * 1024):
                    size += len(data)
                    require(size <= info.file_size, "文件大小异常")
                    digest.update(data)
                    out.write(data)
            if info.filename != MANIFEST:
                entry = inventory[info.filename]
                require(size == info.file_size == entry["size"] and digest.hexdigest() == entry["sha256"],
                        "便携包内文件校验失败")
