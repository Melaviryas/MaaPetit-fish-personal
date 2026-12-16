"""Verify that every command/HTTP example actually belongs to this edition's host API."""
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
HOST = ROOT / "client/src-tauri"

def test_host_api_examples_match_the_desktop_and_web_registries() -> None:
    doc = (HOST / "HOST_API.md").read_text(encoding="utf-8")
    desktop = (HOST / "src/commands/mod.rs").read_text(encoding="utf-8")
    registered_ipc = desktop.split("tauri::generate_handler![", 1)[1].split("]", 1)[0]
    command_registry = set(re.findall(r"^\s*(?:\w+::)*(\w+),", registered_ipc, flags=re.M))
    routes = set()
    for registry in (
        HOST / "crates/maapetit-web/src/lib.rs",
        HOST / "crates/maapetit-web/src/maa/mod.rs",
    ):
        routes.update(re.findall(
            r'(?m)^\s*(get|post|put|delete|patch) "(/[^"]+)" =>',
            registry.read_text(encoding="utf-8"),
        ))
    documented = [row.split("|")[2:4] for row in doc.splitlines() if row.startswith("| ")]
    ipc = {cmd for cmd_cell, _ in documented for cmd in re.findall(r"`(\w+)`", cmd_cell)}
    http = {
        (method.lower(), path)
        for _, web_cell in documented
        for method, path in re.findall(r"`([A-Z]+) (/[^`]+)`", web_cell)
    }
    assert len(ipc) > 20 and len(http) > 15
    assert not (ipc - command_registry), ipc - command_registry
    assert not (http - routes), http - routes
