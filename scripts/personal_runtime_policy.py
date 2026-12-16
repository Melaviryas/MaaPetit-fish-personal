"""Read-only packaging checks for retired transports and non-fishing UI."""
from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

_REMOVED_MODULES = {
    "coastal_samples.py", "telemetry.py", "telemetryService.ts", "silentUpdater.ts",
    "updateService.ts", "UpdatePanel.tsx", "FeedbackSection.tsx", "diagnostic_upload.rs",
}
_ENDPOINTS = re.compile(
    rb'(?:https?://[^\s"\x27]*(?:mirrorchyan\.(?:com|org)|sentry\.io|diagnostics\.maanikki\.cn)'
    rb'|/coastal-samples/upload|/telemetry/events|/updates/(?:install|proxy)|/feedback-nodes'
    rb'|failure_upload_endpoint|PI_MAAPETIT_(?:USAGE_TELEMETRY|TELEMETRY_URL|COASTAL_UPLOAD_URL)'
    rb'|tauri-plugin-http|tauri[-_]plugin[-_]process|@tauri-apps/plugin-process'
    rb'|process:allow-[a-z-]+|plugin:process\|[a-z_]+'
    rb'|telemetry_init|telemetry_set_enabled|check_mirrorchyan_update|begin_update_install'
    rb'|apply_incremental_update|apply_full_update|fallback_update|MANDATORY_AUTO_UPDATE'
    rb'|Automatic Updates \(Always On\)|' + "强制保持最新|软件内自动更新".encode() + rb')',
    re.IGNORECASE,
)
# Check localized feature declarations, not generic words such as "value" or
# guard text for declining a shop dialogue. Raw-fish price estimates are supported.
_RETIRED_UI = re.compile(
    r"(?:stats\.harvest\.|reportKinds\s*[:\"]|"
    r"\b(?:AutoCook|RecipeExplore|AssistAutoBug|AssistAutoCatch|HarvestStatsChanged|"
    r"cropMarketOpenTooltip|flowerWorkbench|cropWorkbench|cookingWorkbench)\b|"
    r"\b(?:bug[- ]catching|insect[- ](?:stats|report)|clamming|"
    r"shore creatures|seasonal fish soup|auto[- ]cooking|tree chopping|"
    r"(?:flower|crop|cooking) workbench|shopping and price alerts)\b|"
    r"捕虫|捕蟲|昆虫統計|昆蟲統計|赶海|趕海|时鱼汤|時魚湯|收益页面|收益頁面|"
    r"花(?:朵)?[杂雜]交|料理食[谱譜]|格[连連]菜市|自动做菜|自動做菜|"
    r"虫取り統計|虫捕り統計|潮干狩り|旬の魚スープ|"
    r"곤충\s*(?:통계|채집|보고서)|조개잡이|곤충\s*포획|제철\s*생선탕|"
    r"bắt côn trùng|thống kê côn trùng|sinh vật bờ biển|súp cá theo mùa|"
    r"tự động nấu ăn|chặt cây theo vạch)", re.IGNORECASE,
)


def _assert_fishing_ui(name: str, path: Path) -> None:
    content = path.read_text(encoding="utf-8")
    if name.startswith("resource/i18n/"):
        import json
        content = json.dumps({k: v for k, v in json.loads(content).items()
                              if k != "task.auto_cook.label" or v not in
                              ("自动做菜", "Auto-Cooking", "Tự động nấu ăn")}, ensure_ascii=False)
    if path.suffix in (".js", ".mjs"):
        content = content.replace('"自动做菜"', '').replace("'自动做菜'", '')
    if found := _RETIRED_UI.search(content):
        raise ValueError(f"Retired non-fishing UI in {name}: {found[0]}")


_LIVE_ROOTS = ("client/src/", "client/src-tauri/src/", "client/src-tauri/crates/",
               "client/src-tauri/capabilities/", "src/", "resource/", "tasks/", "options/")
_MANIFESTS = {"interface.json", "client/src-tauri/Cargo.lock", "client/src-tauri/Cargo.toml",
              "client/pnpm-lock.yaml", "client/package.json"}
_SRC_EXTENSIONS = {".py", ".rs", ".ts", ".tsx", ".json", ".yaml", ".toml", ".lock", ".js", ".html"}


def _assert_safe(name: str, path: Path, *, rust_source: bool = False) -> None:
    parts = PurePosixPath(name)
    if (parts.name in _REMOVED_MODULES or
            {"maapetit-update", "maapetit-telemetry"}.intersection(parts.parts)):
        raise ValueError(f"Retired personal runtime component: {name}")
    data = path.read_bytes()
    end = len(data)
    if rust_source:
        # Inline unit tests at EOF deliberately probe retired API routes.
        marker = re.search(rb'^#\[cfg\(test\)\]\s*\n(?:pub\(super\) )?mod tests\s*\{',
                           data, flags=re.MULTILINE)
        if marker is not None:
            end = marker.start()
    if found := _ENDPOINTS.search(data, 0, end):
        raise ValueError(f"Retired personal runtime transport in {name}: {found[0].decode('utf-8', 'replace')}")


def verify_runtime_sources(root: Path, files: list[Path]) -> None:
    for path in files:
        name = path.relative_to(root).as_posix()
        if (name in _MANIFESTS or name.startswith(_LIVE_ROOTS)) and path.suffix in _SRC_EXTENSIONS:
            if "/tests/" not in name and not name.endswith("/tests.rs"):
                _assert_safe(name, path, rust_source=path.suffix == ".rs")
                if name.startswith(("client/src/i18n/locales/", "resource/i18n/")):
                    _assert_fishing_ui(name, path)


def verify_frontend_bundle(dist: Path) -> None:
    if dist.is_dir():
        for path in dist.rglob("*"):
            if path.suffix in {".js", ".mjs", ".json", ".html", ".css"} and path.is_file():
                name = path.relative_to(dist).as_posix()
                _assert_safe(name, path)
                if path.suffix in {".js", ".mjs", ".json", ".html"}:
                    _assert_fishing_ui(name, path)


def verify_staged_runtime(stage: Path) -> None:
    for rel in ("resource", "tasks", "options", "python/Lib/site-packages/maapetit"):
        for path in (stage / rel).rglob("*"):
            if path.suffix in _SRC_EXTENSIONS and path.is_file():
                name = path.relative_to(stage).as_posix()
                _assert_safe(name, path)
                if name.startswith("resource/i18n/"):
                    _assert_fishing_ui(name, path)
    for name in ("interface.json", "MaaPetit.exe", "maapetitd.exe"):
        path = stage / name
        if path.is_file():
            _assert_safe(name, path)
