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


def test_desktop_handler_registration_resolves_to_defined_tauri_commands() -> None:
    """Check the actual desktop handler even when CI only compiles headless crates."""
    root = HOST / "src/commands"
    registry = (root / "mod.rs").read_text(encoding="utf-8")
    block = registry.split("tauri::generate_handler![", 1)[1].split("]", 1)[0]
    paths = re.findall(r"(?m)^\s*(\w+(?:::\w+)*),", block)
    assert len(paths) > 100
    missing = []
    for path in paths:
        *modules, name = path.split("::")
        module = root.joinpath(*modules)
        files = (module.with_suffix(".rs"), module / "mod.rs") if modules else (root / "mod.rs",)
        declaration = re.compile(
            r"#\[tauri::command(?:\([^\n]*\))?\]\s*"
            r"(?:#\[[^\n]*\]\s*)*(?:pub(?:\([^\n]*\))?\s+)?"
            r"(?:async\s+)?fn\s+" + re.escape(name) + r"\b"
        )
        if not any(file.is_file() and declaration.search(file.read_text(encoding="utf-8")) for file in files):
            missing.append(path)

    # This pure helper is imported by the desktop minimap but not compiled by maapetitd.
    minimap = (root / "minimap.rs").read_text(encoding="utf-8")
    overrides = (root / "minimap_logic.rs").read_text(encoding="utf-8")
    assert "unwrap_or_else(default_overrides_value)" in minimap
    if not re.search(r"(?m)^pub fn default_overrides_value\(\) -> Value", overrides):
        missing.append("minimap_logic::default_overrides_value")
    assert not missing, missing
