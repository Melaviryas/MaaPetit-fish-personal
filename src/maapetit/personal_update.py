"""Windows personal edition updates. Only the desktop's private IPC adapter calls this.

No remote configuration, browser session, shell, elevation, launch, or modification of
the running tree. Downloaded files are never imported, run, or used as instructions.
"""
from __future__ import annotations

import hashlib
import http.client
import json
import os
import re
import shutil
import ssl
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, BinaryIO
from urllib.parse import urlsplit

from .update_data import snapshot
from .update_package import GITHUB, PROJECT, extract, require, safe_directory

API = "api.github.com"
REPO = "Melaviryas/MaaPetit-fish-personal"
MAX_ZIP = 512 * 1024 * 1024
MAX_SUMS = 4096
MAX_FEED = 4 * 1024 * 1024
MAX_PREFS = 2 * 1024 * 1024
_JSON = dict[str, Any]
_VERSION = re.compile(r"(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})(?:-pre\.([1-9][0-9]{0,5}))?")
_HASH = re.compile(r"sha256:[a-f0-9]{64}")


def version_key(text: str) -> tuple[int, int, int, int]:
    match = _VERSION.fullmatch(text)
    require(match is not None, "无法识别个人版版本号")
    assert match
    return (int(match[1]), int(match[2]), int(match[3]), int(match[4] or 1000000))


def _loopback(raw: str) -> tuple[str, int] | None:
    if "=" in raw:
        raw = next((v[6:] for v in raw.split(";") if v.lower().startswith("https=")), "")
    match = re.fullmatch(r"(?:http://)?(127\.0\.0\.1|localhost|\[::1\]):([0-9]{1,5})", raw.strip(), re.I)
    if match and 0 < int(match[2]) <= 65535:
        return ("::1" if match[1] == "[::1]" else "127.0.0.1", int(match[2]))
    return None


def _system_proxy() -> tuple[str, int] | None:
    if sys.platform == "win32":
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r"Software\Microsoft\Windows\CurrentVersion\Internet Settings") as key:
                if winreg.QueryValueEx(key, "ProxyEnable")[0] == 1:
                    return _loopback(str(winreg.QueryValueEx(key, "ProxyServer")[0]))
        except OSError:
            pass
    return None


def _request(host: str, path: str, limit: int, *, stream: BinaryIO | None = None,
             expected: int | None = None, deadline: float) -> bytes:
    """Only an OS loopback HTTP CONNECT proxy. No auth, cookies or API redirects. One CDN hop."""
    context = ssl.create_default_context()
    for hop in range(2):
        require(time.monotonic() < deadline, "连接 GitHub 超时")
        proxy = _system_proxy()
        if proxy:
            conn = http.client.HTTPSConnection(*proxy, timeout=20, context=context)
            conn.set_tunnel(host, port=443)  # TLS and hostname check still use the GitHub host.
        else:
            conn = http.client.HTTPSConnection(host, timeout=20, context=context)
        try:
            conn.request("GET", path, headers={"User-Agent": PROJECT,
                         "Accept": "application/vnd.github+json" if host == API else "application/octet-stream",
                         "Accept-Encoding": "identity"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                loc = response.getheader("Location") or ""
                require(hop == 0 and host == "github.com" and len(loc) <= 8192
                        and loc.isascii() and not re.search(r"[\x00-\x20\\\x7f]", loc), "下载地址异常")
                target = urlsplit(loc)
                require(target.scheme == "https" and target.netloc == "release-assets.githubusercontent.com"
                        and target.path.startswith("/github-production-release-asset/")
                        and not target.fragment, "下载地址不属于 GitHub 发布附件")
                host = target.netloc
                path = target.path + ("?" + target.query if target.query else "")
                continue
            require(response.status == 200, f"GitHub 返回 {response.status}，请稍后重试")
            length = response.getheader("Content-Length")
            if length is not None:
                require(length.isdecimal() and int(length) <= limit
                        and (expected is None or int(length) == expected), "GitHub 附件长度不符")
            require(response.getheader("Content-Encoding") in (None, "identity"), "异常的响应编码")
            body = bytearray()
            received = 0
            digest = hashlib.sha256()
            while True:
                require(time.monotonic() < deadline, "GitHub 下载超时")
                chunk = response.read1(min(limit - received + 1, 256 * 1024))
                if not chunk:
                    break
                received += len(chunk)
                require(received <= limit, "GitHub 文件超过大小限制")
                if stream is None:
                    body.extend(chunk)
                else:
                    digest.update(chunk)
                    stream.write(chunk)
            require((expected is None or received == expected)
                    and (length is None or received == int(length)), "GitHub 文件下载不完整")
            return bytes(body) if stream is None else digest.digest()
        finally:
            conn.close()
    raise ValueError("下载重定向过多")


def _asset(item: _JSON, name: str, limit: int) -> _JSON | None:
    assets = item.get("assets")
    if not isinstance(assets, list):
        return None
    files = [f for f in assets if isinstance(f, dict) and f.get("name") == name]
    if len(files) != 1:
        return None
    file = files[0]
    size = file.get("size")
    digest = file.get("digest")
    if (type(size) is not int or not 0 < size <= limit or not isinstance(digest, str)
            or not _HASH.fullmatch(digest) or file.get("state") != "uploaded"
            or file.get("browser_download_url") != f"{GITHUB}/releases/download/{item['tag_name']}/{name}"):
        return None
    return {"name": name, "size": size, "sha256": digest[7:]}


def catalog(root: Path, current: str, releases: list[Any]) -> _JSON:
    installed = version_key(current)
    result: _JSON = {"current": current, "stable": None, "preview": None}
    seen: set[str] = set()
    for item in releases:
        if not isinstance(item, dict) or item.get("draft") is not False or type(item.get("prerelease")) is not bool:
            continue
        tag = item.get("tag_name")
        if (not isinstance(tag, str) or not tag.startswith("v") or not _VERSION.fullmatch(tag[1:])
                or item.get("html_url") != f"{GITHUB}/releases/tag/{tag}"):
            continue
        version = tag[1:]
        # The old 0.5.x series had prereleases with plain-looking tags; show, never install.
        if not item["prerelease"] and "-" in version:
            continue
        require(version not in seen, "GitHub 返回重复版本，请刷新")
        seen.add(version)
        channel = "preview" if item["prerelease"] else "stable"
        key = version_key(version)
        if result[channel] and key < version_key(result[channel]["version"]):
            continue
        name = f"{PROJECT}-{tag}-win-x64"
        package = _asset(item, name + ".zip", MAX_ZIP)
        sums = _asset(item, "SHA256SUMS", MAX_SUMS)
        commit = item.get("target_commitish")
        notes = item.get("body")
        candidate = {
            "version": version, "newer": key > installed, "preview": item["prerelease"],
            "notes": notes[:20000] if isinstance(notes, str) else "",
            "folder": str(root.parent / name), "package": package, "sums": sums,
            "commit": commit if isinstance(commit, str) and re.fullmatch(r"[0-9a-f]{40}", commit) else None,
        }
        fingerprint = hashlib.sha256(json.dumps(candidate, sort_keys=True).encode()).hexdigest()
        candidate["token"] = (fingerprint if candidate["newer"] and package and sums
                              and ("-" in version) == item["prerelease"] else None)
        result[channel] = candidate
    return result


def discover(root: Path, current: str) -> _JSON:
    deadline = time.monotonic() + 45
    releases: list[Any] = []
    for page in range(1, 6):
        res = _request(API, f"/repos/{REPO}/releases?per_page=100&page={page}", MAX_FEED, deadline=deadline)
        batch = json.loads(res)
        require(isinstance(batch, list) and len(batch) <= 100, "发布列表格式异常")
        releases.extend(batch)
        if len(batch) < 100:
            return catalog(root, current, releases)
    raise ValueError("发布记录太多，请直接查看 GitHub")


def _download(candidate: _JSON, archive: Path) -> None:
    package = candidate["package"]
    sums = candidate["sums"]
    prefix = f"/{REPO}/releases/download/v{candidate['version']}/"
    deadline = time.monotonic() + 900
    listing = _request("github.com", prefix + "SHA256SUMS", MAX_SUMS,
                       expected=sums["size"], deadline=deadline)
    require(hashlib.sha256(listing).hexdigest() == sums["sha256"], "SHA256SUMS 摘要不匹配")
    expected = (package["sha256"] + "  " + package["name"]).encode("ascii")
    require(listing in (expected, expected + b"\n", expected + b"\r\n"), "SHA256SUMS 名称或摘要不匹配")
    with archive.open("xb") as out:
        digest = _request("github.com", prefix + package["name"], MAX_ZIP,
                          expected=package["size"], stream=out, deadline=deadline)
        out.flush()
        os.fsync(out.fileno())
    require(digest.hex() == package["sha256"], "便携包 SHA-256 不匹配")


def install(root: Path, current: str, token: str, prefs: _JSON) -> _JSON:
    require(re.fullmatch(r"[a-f0-9]{64}", token) is not None, "确认已失效")
    # Re-fetch instead of trusting any filename, host, digest, version or path from JS.
    fresh = discover(root, current)
    candidate = next((fresh[k] for k in ("stable", "preview")
                      if fresh[k] and fresh[k]["token"] == token), None)
    if not candidate:
        raise ValueError("版本或附件已变化，请重新检查并确认")
    destination = Path(candidate["folder"])
    safe_directory(root.parent)
    safe_directory(root)
    require(not os.path.lexists(destination), "同名目录已存在，不会覆盖。请先检查相邻文件夹")
    require(shutil.disk_usage(root.parent).free >= candidate["package"]["size"] + 1024**3,
            "可用磁盘空间不足，请先腾出空间")
    with tempfile.TemporaryDirectory(prefix=".maapetit-stage-", dir=root.parent) as tmp:
        work = Path(tmp)
        safe_directory(work)
        archive = work / "portable.zip"
        _download(candidate, archive)
        payload = work / "payload"
        extract(archive, payload, candidate["version"], candidate["commit"])
        archive.unlink()  # Fail before publication if a scanner still has the temporary ZIP open.
        copied = snapshot(root, payload, prefs)
        safe_directory(payload)
        # Windows rename refuses to replace an existing destination, even an empty one.
        require(not os.path.lexists(destination), "目标目录已存在，安装取消")
        payload.rename(destination)
    return {"folder": str(destination), "version": candidate["version"], "copied": copied}


def run(root: Path, request: _JSON) -> _JSON:
    safe_directory(root)
    pi = root / "interface.json"
    require(pi.stat().st_size < 1024 * 1024, "个人版清单异常")
    info = json.loads(pi.read_bytes())
    current = request["current"]
    require(info["github"] == GITHUB and info["version"] == current and info["name"] == "MaaPetit",
            "当前个人版版本信息不一致，请手动检查安装目录")
    if request["op"] == "extensions":
        from .personal_extensions import manage
        try:
            return manage(root, current, request["action"])
        except OSError:
            raise ValueError("无法读写扩展设置。请检查文件权限、空间及占用情况。") from None
    if request["op"] == "check":
        return discover(root, current)
    if request["op"] == "install":
        return install(root, current, request["token"], request["prefs"])
    raise ValueError("无效操作")


def main() -> None:
    try:
        require(sys.platform == "win32", "只支持 Windows 便携版")
        root = Path(sys.executable).resolve().parent.parent
        require(root == Path.cwd().resolve() and (root / "MaaPetit.exe").is_file(), "不在便携版目录")
        raw = sys.stdin.buffer.read(MAX_PREFS + 4096)
        require(len(raw) <= MAX_PREFS + 2048, "设置过大，请手动下载")
        result = {"ok": run(root, json.loads(raw))}
    except (TimeoutError, OSError, http.client.HTTPException):
        result = {"error": "无法连接 GitHub 或读写安装目录。请检查网络、空间和目录权限，或从个人版发布页手动下载。旧版未覆盖。"}
    except (ValueError, KeyError, TypeError, AssertionError) as exc:
        result = {"error": str(exc)[:150] if type(exc) is ValueError else "发布清单格式不符，已取消"}
    except Exception:
        result = {"error": "便携包不完整或不兼容，已取消，旧版未覆盖"}
    sys.stdout.buffer.write(json.dumps(result, ensure_ascii=False).encode("utf-8"))


if __name__ == "__main__":
    main()
