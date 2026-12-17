"""Exercise the real extension CLI dispatch on temporary, isolated portable directories."""
import io
import json
import os
import stat
import zipfile
from pathlib import Path

import pytest
import release
from maapetit import personal_extensions as ext, personal_update
from maapetit.update_data import snapshot

HOST = "0.6.2-pre.2"
ID = "ext.fertilizer"
SAMPLE = json.loads((release.ROOT / "resource/extensions/npk.json").read_bytes())
SETTINGS = {"level": 6, "counts": [2, 3] + [0] * 38}


def package(payload=None, *, name="manifest.json", extra=None, link=False):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        info = zipfile.ZipInfo(name)
        info.compress_type = zipfile.ZIP_DEFLATED
        if link:
            info.external_attr = stat.S_IFLNK << 16
        z.writestr(info, json.dumps(payload or SAMPLE) if not isinstance(payload, bytes) else payload)
        if extra:
            z.writestr(extra, b"do-not-load")
    return list(buf.getvalue())


def action(root, operation, **kwargs):
    return personal_update.run(root, {"op": "extensions", "current": HOST,
                                      "action": {"type": operation, **kwargs}})


def change(root, operation, key=ID, **kwargs):
    return action(root, operation, id=key, revision=action(root, "list")["revision"], **kwargs)


def install(root, archive, expected="install"):
    offer = action(root, "preview", archive=archive)
    assert offer["kind"] == expected
    return action(root, "install", archive=archive, revision=offer["revision"], token=offer["token"])


@pytest.fixture
def root(tmp_path, monkeypatch):
    monkeypatch.setattr(personal_update, "_request", lambda *_a, **_kw: pytest.fail("unexpected network"))
    pi = {"version": HOST, "name": "MaaPetit", "github": personal_update.GITHUB}
    (tmp_path / "interface.json").write_text(json.dumps(pi))
    release.stage_extension_example(tmp_path)
    return tmp_path


def test_real_packaged_example_and_portable_snapshot(root, tmp_path):
    archive = list((root / "resource/extensions/npk.zip").read_bytes())
    assert action(root, "list")["items"] == []
    assert action(root, "preview", archive=archive)["manifest"] == SAMPLE
    assert not (root / "config").exists()
    assert install(root, archive)["items"][0]["enabled"]
    change(root, "save", data=SETTINGS)
    assert action(root, "list")["items"][0]["data"] == SETTINGS
    assert not change(root, "enable", enabled=False)["items"][0]["enabled"]
    with pytest.raises(ValueError):
        change(root, "save", data=SETTINGS)
    another = tmp_path / "side"
    another.mkdir()
    assert snapshot(root, another, {}) == 1
    read = ext.manage(another, "0.6.2", {"type":"list"})["items"][0]
    assert not read["enabled"] and read["data"] == SETTINGS
    change(root, "enable", enabled=True)
    incompatible = ext.manage(root, "0.7.0", {"type":"list"})["items"][0]
    assert not incompatible["enabled"] and "不兼容" in incompatible["reason"]
    again = action(root, "list")
    with pytest.raises(ValueError, match="不兼容"):
        ext.manage(root, "0.7.0", dict(type="enable", id=ID, enabled=True, revision=again["revision"]))
    assert action(root, "list") == again


def test_uninstall_restore_erase_and_isolation(root):
    stats = root / "config/fishing_stats/CN/100000001.json"
    stats.parent.mkdir(parents=True)
    stats.write_bytes(b'{"fish":33}')
    install(root, package())
    change(root, "save", data=SETTINGS)
    second = dict(SAMPLE, name="备用配比", id="ext.spare")
    install(root, package(second))
    change(root, "save", second["id"], data=dict(SETTINGS, level=8))
    with pytest.raises(ValueError):
        change(root, "erase")
    after = change(root, "uninstall")
    assert len(after["items"]) == 1 and action(root, "list") == after
    assert after["items"][0]["data"]["level"] == 8
    new = root / "next"
    new.mkdir()
    assert snapshot(root, new, {}) == 2
    assert ext.manage(new, HOST, {"type":"list"}) == after
    restored = install(root, package(), "restore")
    assert restored["items"][0]["data"] == SETTINGS
    change(root, "uninstall")
    with pytest.raises(ValueError):
        action(root, "erase", id=ID, revision=after["revision"])
    cleared = change(root, "erase")
    assert cleared["items"][0] == after["items"][0]
    restored = install(root, package(), "restore")
    assert restored["items"][0]["data"] is None
    assert stats.read_bytes() == b'{"fish":33}'
    assert (new / stats.relative_to(root)).read_bytes() == stats.read_bytes()


def test_upgrade_preserves_data_and_preferences_and_binds_source(root):
    install(root, package())
    change(root, "save", data=SETTINGS)
    change(root, "enable", enabled=False)
    upgraded = install(root, package(dict(SAMPLE, name="新配比", version="1.0.1")), "upgrade")
    row = upgraded["items"][0]
    assert row["data"] == SETTINGS and not row["enabled"] and row["manifest"]["name"] == "新配比"
    for override in ({"version":"1.0.1"}, {"version":"0.9.0"}, {"source":"different/repo@v1","version":"1.1.0"},
                     {"id":"ext.other", "name":"新配比"}):
        with pytest.raises(ValueError):
            action(root, "preview", archive=package(dict(SAMPLE, **override)))
    assert action(root, "list") == upgraded


def test_compatibility_consent_and_stale_revision(root):
    incompatible = package(dict(SAMPLE, minHost="0.6.3"))
    p = action(root, "preview", archive=incompatible)
    assert p["reason"]
    for data, token in [(incompatible, p["token"]), (package(), p["token"])]:
        with pytest.raises(ValueError):
            action(root, "install", archive=data, revision=p["revision"], token=token)
    install(root, package())
    with pytest.raises(ValueError):
        action(root, "uninstall", id=ID, revision=p["revision"])


@pytest.mark.parametrize("archive", [
    package(name="../manifest.json"), package(name=r".\manifest.json"), package(name="Manifest.json"),
    package(name="manifest.json:stream"), package(link=True), package(extra="extension.py"),
    package(extra="CONFIG/fishing_stats/default.json"), package(extra="Manifest.json"),
    package(b'{"schema":1,"schema":2}'), package(b"{}" + b" " * 8192), [0] * 16385,
    package(dict(SAMPLE, id="ext.a/../b")), package(dict(SAMPLE, id="__proto__")),
    package(dict(SAMPLE, source="https://example.invalid/")), package(dict(SAMPLE, command="hidden")),
    package(dict(SAMPLE, action="auto_cook")), package(dict(SAMPLE, action="https://example.invalid")),
    package(dict(SAMPLE, version="v0.6.2")), package(dict(SAMPLE, schema=True)),
    package(dict(SAMPLE, name="自动做菜")), package(dict(SAMPLE, name="扩 展 功 能")),
    package(dict(SAMPLE, name="<script>")), package(dict(SAMPLE, name="渔获\u202e")),
    [34] + package(), package() + [1], package()[:-15], package(b"{\xff}"),
], ids=lambda _item: None)
def test_package_rejected_without_touching_files(root, archive):
    with pytest.raises(ValueError):
        action(root, "preview", archive=archive)
    assert not (root / "config").exists()


@pytest.mark.parametrize("data", [None, {}, dict(SETTINGS, level=False), dict(SETTINGS, counts=[0] * 39),
                                  dict(SETTINGS, counts=[3] * 40), dict(SETTINGS, path="../../bad"),
                                  dict(SETTINGS, counts=[False]*40), dict(SETTINGS, counts=[-1]*40)])
def test_invalid_settings_do_not_mutate(root, data):
    original = install(root, package())
    with pytest.raises(ValueError):
        change(root, "save", data=data)
    assert action(root, "list") == original


def test_no_links_or_corruption_recovery_by_overwrite(root):
    install(root, package())
    path = root / "config/extensions/registry.json"
    side = root / "copy"
    os.link(path, side)
    with pytest.raises(ValueError):
        action(root, "list")
    side.unlink()
    path.write_bytes(b'{"schema":1,"items":{"ext.malformed":{}}}')
    with pytest.raises(ValueError):
        action(root, "preview", archive=package())
    assert path.read_bytes() == b'{"schema":1,"items":{"ext.malformed":{}}}'


@pytest.mark.skipif(os.name == "nt", reason="Creating a symlink may require Windows Developer Mode")
@pytest.mark.parametrize("folder", ["config", "config/extensions", "config/extensions/registry.json"])
def test_no_symlink_writes(root, folder):
    elsewhere = root / "elsewhere"
    elsewhere.mkdir()
    link = root / folder
    link.parent.mkdir(exist_ok=True, parents=True)
    link.symlink_to(elsewhere, target_is_directory=True)
    with pytest.raises(ValueError):
        install(root, package())
    assert not list(elsewhere.iterdir())


def test_interrupted_commit_keeps_previous_registry(root, monkeypatch):
    original = install(root, package())
    def fail(*_args):
        raise OSError("busy")
    monkeypatch.setattr(ext.os, "replace", fail)
    with pytest.raises(ValueError, match="文件权限"):
        change(root, "save", data=SETTINGS)
    assert action(root, "list") == original
    assert not list(root.rglob("*.tmp"))
