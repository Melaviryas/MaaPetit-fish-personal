"""Run inside a disposable extraction using its embedded Python, without game input."""
from pathlib import Path
import json
import hashlib
import tempfile
import shutil
import os
import sys
from typing import cast


def check():
    root = Path.cwd()
    assert (root / "integrity-manifest.json").exists()
    assert not (root / "integrity-manifest.sig").exists()
    manifest = json.loads((root / "integrity-manifest.json").read_bytes())
    assert manifest["version"] == json.loads((root / "interface.json").read_bytes())["version"]
    for name, item in {**manifest["tier1"], **manifest["tier2"]}.items():
        with (root / name).open("rb") as f:
            assert hashlib.file_digest(f, "sha256").hexdigest() == item["sha256"], name
    stats = root / 'config/fishing_stats'
    assert not stats.exists()
    os.environ["MAAPETIT_ROOT"] = str(root)
    from maapetit.agent.action.cooking import CookingVision, Runtime, run_auto_cook_loop
    import numpy as np

    class Blank:
        stopped = False
        def log(self, *args, **kwargs):
            pass
        def capture(self):
            return np.zeros((720, 1280, 3), dtype=np.uint8)
        def sleep(self, seconds):
            pass

    def snapshot():
        return {f.relative_to(stats): (f.read_bytes(), f.stat().st_mtime_ns)
                for f in stats.rglob('*') if f.is_file()}

    for legacy in (False, True):
        if legacy:
            with tempfile.TemporaryDirectory() as folder:
                source = Path(folder)
                (source / 'CN').mkdir()
                for n, file in enumerate(['default.json', 'CN/100000001.json', 'CN/100000002.json']):
                    (source / file).write_text(json.dumps(dict(scope='fishing_stats', total=10+n)))
                shutil.copytree(source, stats)
        before = snapshot()
        vision = CookingVision()
        assert vision.auto_cook_ready
        result = run_auto_cook_loop(cast(Runtime, Blank()), vision, start_wait_sec=0.2)
        assert result.stop_reason == 'cooking_ui_not_found' and not result.rounds
        assert before == snapshot() and stats.exists() == legacy
        print("Verified missing menu, no input and unchanged ledgers, legacy =", legacy)


if __name__ == '__main__':
    if Path(sys.executable).resolve() != (Path.cwd() / "python/python.exe").resolve():
        raise SystemExit("Use the disposable Windows package interpreter")
    check()
