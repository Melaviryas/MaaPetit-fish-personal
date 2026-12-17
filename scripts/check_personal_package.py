"""Exercise the packaged Python module and validate the actual release ZIP without any network."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from maapetit.personal_update import catalog
from maapetit.update_data import snapshot
from maapetit.update_package import extract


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
        assert (new / uid).read_bytes() == (old / uid).read_bytes()
    print("Packaged updater smoke test passed; no download, program launch or game input.")


if __name__ == "__main__":
    check()
