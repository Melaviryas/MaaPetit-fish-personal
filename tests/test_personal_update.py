"""No network or local user files; use the actual portable updater entry and ZIP reader."""
import hashlib
import io
import json
import os
from pathlib import Path
import stat
import time
from types import SimpleNamespace
import zipfile

import pytest

from maapetit import personal_update as update, update_package as package

OLD = "0.6.2-pre.1"
NEW = "0.6.2-pre.2"
COMMIT = "4" * 40


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pi(version):
    return json.dumps({"version": version, "github": package.GITHUB, "name": "MaaPetit"}).encode()


def portable(version, bad=""):
    files = {name: b"test" for name in package.ROOT_FILES | package.REQUIRED}
    files.pop(package.MANIFEST)
    files["interface.json"] = pi(version)
    files[f"ver{version}.txt"] = version.encode()
    manifest = {
        "version": version, "commit": COMMIT[:12], "platform": "windows-x86_64", "hash_alg": "sha256",
        "schema_version": 1, "symlinks": {}, "tier2": {},
        "tier1": {name: {"sha256": digest(blob), "size": len(blob)} for name, blob in files.items()},
    }
    if bad == "hash":
        files["MaaPetit.exe"] = b"oops"
    elif bad == "platform":
        manifest["platform"] = "linux"
    elif bad == "foreign":
        files["config/mxu-MaaPetit.json"] = b"{}"
    elif bad == "duplicate":
        files["python/PYTHON.EXE"] = b"evil"
    elif bad == "unlisted":
        files["python/helper.exe"] = b"evil"
    elif bad == "ratio":
        files["python/big"] = bytes(1_000_000)
    elif bad == "missing":
        files.pop("python/python.exe")
    files[package.MANIFEST] = json.dumps(manifest).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for key, value in files.items():
            if bad == "symlink" and key == "MaaPetit.exe":
                key = zipfile.ZipInfo(key)
                key.external_attr = stat.S_IFLNK << 16
            z.writestr(key, value)
    return buf.getvalue()


def release(version=NEW, blob=b"test"):
    tag = "v" + version
    name = f"{package.PROJECT}-{tag}-win-x64.zip"
    data = {name: blob, "SHA256SUMS": f"{digest(blob)}  {name}\n".encode()}
    return ({
        "tag_name": tag, "draft": False, "prerelease": "-" in version, "target_commitish": COMMIT,
        "html_url": f"{package.GITHUB}/releases/tag/{tag}", "body": "<b>Plain text</b>",
        "assets": [{"name": filename, "size": len(payload), "digest": "sha256:" + digest(payload),
                    "state": "uploaded", "browser_download_url": f"{package.GITHUB}/releases/download/{tag}/{filename}"}
                   for filename, payload in data.items()],
    }, data)


@pytest.mark.parametrize(("left", "right"), [
    ("0.6.1", OLD), ("0.6.2-pre.2", "0.6.2-pre.10"), ("0.6.2-pre.10", "0.6.2"), ("0.6.2", "0.6.3-pre.1"),
])
def test_order(left, right):
    assert update.version_key(left) < update.version_key(right)


def test_channels_and_untrusted_metadata(tmp_path):
    stable, _ = release("0.6.1")
    historic, _ = release("0.5.4")
    historic["prerelease"] = True
    preview, _ = release()
    invalid, _ = release("20.3.1")
    invalid["html_url"] = "https://example.invalid"
    draft, _ = release("2.0.0")
    draft["draft"] = True
    first = update.catalog(tmp_path, OLD, [invalid, draft, stable, historic])
    assert not first["stable"]["newer"] and not first["preview"]["newer"]
    assert not first["preview"]["token"] and not first["stable"]["token"]
    second = update.catalog(tmp_path, OLD, [preview, stable])
    assert second["preview"]["token"] and second["preview"]["newer"]
    assert not update.catalog(tmp_path, NEW, [preview])["preview"]["token"]
    preview["assets"][0]["browser_download_url"] += "?domain=untrusted"
    assert not update.catalog(tmp_path, OLD, [preview])["preview"]["token"]


@pytest.mark.parametrize("bad", [
    "/absolute", "a\\b", "C:/temp", "..", "tasks/../file", "a//b", "python/foo:bar", "a/aux",
    "CON.txt", "task/COM1.dll", "LPT²", "python/a.", "a/b ", "a/\x00", "a/*b", "~temp",
])
def test_unsafe_windows_names(bad):
    with pytest.raises(ValueError):
        package.safe_name(bad)


@pytest.mark.parametrize("bad", ["hash", "platform", "foreign", "duplicate", "unlisted", "ratio", "missing", "symlink"])
def test_bad_package(tmp_path, bad):
    archive = tmp_path / "bad.zip"
    archive.write_bytes(portable(NEW, bad))
    with pytest.raises(ValueError):
        package.extract(archive, tmp_path / "out", NEW, COMMIT)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    root = tmp_path / "旧版 测试目录"
    root.mkdir()
    (root / "interface.json").write_bytes(pi(OLD))
    files = {
        "config/fishing_stats/default.json": b'{"count": 5}',
        "config/fishing_stats/CN/100000001.json": b'{"count": 7}',
        "config/extensions/data/demo/options.json": b'{"n": 23}',
        "config/account_state.json": b'{"uid":"100000001"}',
        "config/mxu-MaaPetit.json": json.dumps({
            "version": "1.0", "settings": {"theme": "dark", "autoRunOnLaunch": True,
                       "externalNotification": {"enable": True, "webhook": "secret"}},
            "instances": [{"name": "route", "schedulePolicies": [{"id": "a", "enabled": True}],
                           "tasks": [{"taskName": "fishing_summit", "id": "42"},
                                     {"taskName": "__MXU_LAUNCH__", "id": "17"}],
                           "preActions": [{"program": "never"}]}],
        }).encode(),
        "logs/diagnostic.zip": b"dummy", "config/fishing_stats/store.lock": b"dummy",
        "logs/run.exe": b"dummy", "config/personal-fishing-notices-v1.json": b'{"local": true}',
        "config/extensions/program.py": b"dummy",
    }
    for name, data in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    metadata, responses = release(blob=portable(NEW))
    calls = []

    def fetch(host, path, limit, *, stream=None, expected=None, deadline):
        calls.append((host, path))
        if host == update.API:
            assert path == "/repos/Melaviryas/MaaPetit-fish-personal/releases?per_page=100&page=1"
            return json.dumps([metadata]).encode()
        assert host == "github.com"
        data = responses[path.split("/")[-1]]
        if stream is None:
            return data
        stream.write(data)
        return hashlib.sha256(data).digest()

    monkeypatch.setattr(update, "_request", fetch)
    monkeypatch.setattr(update.shutil, "disk_usage", lambda _: SimpleNamespace(free=8*1024**3))
    summary = update.run(root, {"op":"check", "current": OLD})
    assert len(calls) == 1 and summary["preview"]["newer"]
    request = {"op":"install", "current": OLD, "token": summary["preview"]["token"],
               "prefs": {"personal.cooking.1": "{}", "fish-personal.4:42": "{}"}}
    return SimpleNamespace(root=root, target=Path(summary["preview"]["folder"]), request=request, files=files,
                           responses=responses, metadata=metadata, calls=calls)


def test_confirmed_install_and_rollback(setup):
    r = update.run(setup.root, setup.request)
    assert r["folder"] == str(setup.target) and r["version"] == NEW
    for name, data in setup.files.items():
        assert (setup.root / name).read_bytes() == data
        target = setup.target / name
        if name.endswith((".lock", ".exe", ".py", "notices-v1.json")):
            assert not target.exists()
        elif name.endswith("mxu-MaaPetit.json"):
            config = json.loads(target.read_bytes())
            assert config["settings"] == {"theme":"dark"}
            row = config["instances"][0]
            assert row["tasks"] == [{"taskName":"fishing_summit", "id":"42"}]
            assert not row["schedulePolicies"][0]["enabled"] and "preActions" not in row
        else:
            assert target.read_bytes() == data
    assert json.loads((setup.target / "config/personal-update-transfer.json").read_bytes()) == setup.request["prefs"]
    assert len(setup.calls) == 4
    with pytest.raises(ValueError, match="同名目录"):
        update.run(setup.root, setup.request)


@pytest.mark.parametrize("failure", ["stale", "digest", "zip", "disk", "snapshot", "version", "commit"])
def test_failure_never_replaces_or_leaves_partial_install(monkeypatch, setup, failure):
    if failure == "stale":
        setup.metadata["body"] = "changed"
    if failure == "digest":
        setup.responses["SHA256SUMS"] = b"bogus"
    if failure == "zip":
        setup.responses[setup.metadata["assets"][0]["name"]] = b"corrupt"
    if failure == "disk":
        monkeypatch.setattr(update.shutil, "disk_usage", lambda _: SimpleNamespace(free=0))
    if failure == "snapshot":
        setup.request["prefs"] = {"webhook": "never"}
    if failure == "version":
        setup.request["current"] = "0.1.0"
    if failure == "commit":
        setup.metadata["target_commitish"] = "b" * 40
        setup.request["token"] = update.catalog(setup.root, OLD, [setup.metadata])["preview"]["token"]
    with pytest.raises(ValueError):
        update.run(setup.root, setup.request)
    assert list(setup.root.parent.iterdir()) == [setup.root]
    assert all((setup.root / name).read_bytes() == data for name, data in setup.files.items())


def test_hardlink_not_copied(setup):
    try:
        os.link(setup.root / "interface.json", setup.root / "logs/hardlink.txt")
    except OSError:
        pytest.skip("Hard links unavailable here")
    with pytest.raises(ValueError):
        update.run(setup.root, setup.request)
    assert not setup.target.exists()


def test_update_path_and_session_expiry():
    assert update._loopback("http=localhost:3128;https=127.0.0.1:7890") == ("127.0.0.1",7890)
    assert update._loopback("http://[::1]:8080") == ("::1",8080)
    for raw in ["proxy.invalid:80", "user:pass@127.0.0.1:8080", "127.0.0.1:0", "127.0.0.1:65536"]:
        assert update._loopback(raw) is None
    with pytest.raises(ValueError):
        update._request(update.API, "/", 10, deadline=time.monotonic()-1)


def test_no_non_github_redirects(monkeypatch):
    class Fake:
        status = 302
        def __init__(self, *args, **kwargs): pass
        def request(self, *args, **kwargs): pass
        def getresponse(self): return self
        def getheader(self, key): return self.redirect
        def close(self): pass
    monkeypatch.setattr(update, "_system_proxy", lambda: None)
    monkeypatch.setattr(update.http.client, "HTTPSConnection", Fake)
    for url in ["https://example.com/other", "https://release-assets.githubusercontent.com@bad.test/",
                "http://release-assets.githubusercontent.com/github-production-release-asset/123"]:
        Fake.redirect = url
        with pytest.raises(ValueError):
            update._request("github.com", "/", 10, deadline=time.monotonic()+20)
