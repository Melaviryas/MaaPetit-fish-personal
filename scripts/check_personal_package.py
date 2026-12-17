"""Exercise the packaged Python module and validate the actual release ZIP without any network."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from typing import Any

from maapetit.personal_update import catalog
from maapetit.update_data import snapshot
from maapetit.update_package import extract


def check_extensions(root: Path, version: str) -> None:
    """Use a fresh process on each call in the disposable, fully extracted package."""
    archive = list((root / "resource/extensions/npk.zip").read_bytes())

    def operate(kind: str, **fields: Any) -> dict[str, Any]:
        request = {"op": "extensions", "current": version, "action": {"type": kind, **fields}}
        result = subprocess.run(
            [str(root / "python/python.exe"), "-I", "-B", "-S", "-X", "utf8", "-m", "maapetit.personal_update"],
            input=json.dumps(request).encode(), cwd=root, capture_output=True, timeout=30, check=True)
        reply = json.loads(result.stdout)
        assert "ok" in reply, reply.get("error")
        return dict(reply["ok"])

    def install() -> dict[str, Any]:
        preview = operate("preview", archive=archive)
        assert preview["manifest"]["id"] == "ext.fertilizer" and not preview["reason"]
        return operate("install", revision=preview["revision"], token=preview["token"], archive=archive)

    assert operate("list")["items"] == []
    entries = install()
    assert entries["items"][0]["enabled"]
    data = {"level": 3, "counts": [2] + [0] * 39}
    saved = operate("save", id="ext.fertilizer", data=data, revision=entries["revision"])
    assert operate("list")["items"][0]["data"] == data
    operate("uninstall", id="ext.fertilizer", revision=saved["revision"])
    assert operate("list")["items"] == []
    assert install()["items"][0]["data"] == data


def check() -> None:
    root = Path.cwd()
    version = json.loads((root / "interface.json").read_bytes())["version"]
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-S", "-X", "utf8", "-m", "maapetit.personal_update"],
        input=json.dumps({"op": "smoke", "current": version}).encode(),
        capture_output=True, timeout=30, check=True,
    )
    assert json.loads(result.stdout) == {"error": "无效操作"}
    assert catalog(root, version, [])["current"] == version
    with tempfile.TemporaryDirectory(dir=root.parent) as work:
        old, new = Path(work) / "previous", Path(work) / "portable"
        extract(Path(sys.argv[1]), new, version, os.environ["GITHUB_SHA"])
        uid = Path("config/fishing_stats/CN/100000001.json")
        (old / uid).parent.mkdir(parents=True)
        (old / uid).write_bytes(b'{"count": 7}')
        assert snapshot(old, new, {"personal.update.prefs.v1": "{}"}) == 1
        check_extensions(new, version)
        assert (new / uid).read_bytes() == (old / uid).read_bytes()
    print("Packaged updater and extension lifecycle smoke tests passed; no download, program launch or game input.")


if __name__ == "__main__":
    check()
