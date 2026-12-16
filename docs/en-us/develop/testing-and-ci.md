# Testing, CI & Release

CI selects checks by changed paths. Release packaging starts separately via `workflow_dispatch` on `main` or `release/*`.

## Local Verification Commands

### 1. Manifest, Lockfile & Syntax Gate

Run from the repository root with Python `3.11+`:

```powershell
uv run --frozen python scripts/release.py check
```

`verify_source()` validates all of the following in a couple of seconds:

- `uv.lock` is in sync with `pyproject.toml` (`uv lock --check --offline --no-cache`).
- `client/package.json`, `client/src-tauri/tauri.conf.json`, and `client/src-tauri/Cargo.toml` share the exact same client version string.
- Every OCR file in `build/resource-models.lock.json` (`det.onnx`, `rec.onnx`, `keys.txt`) matches its pinned byte size and SHA-256 hash.
- Every fragment in `interface.json` `import` and every locale dictionary in `interface.json` `languages` exists on disk.
- Every changelog fragment in `changelog.d/` matches `<short-slug>.<feat|opt|fix|refactor|docs>.md` and contains valid single-level `- ` bullet entries.
- Every tracked `.json` file (excluding JSONC `tsconfig*.json`) parses cleanly, every `.py` file passes `compile()`, and no tracked source file reaches GitHub's `100 MiB` limit.

### 2. Python Unit Test Suite (`pytest`)

Sync the locked Python environment with `uv` (automatically provisions CPython `3.12.10` and all pinned runtime + dev/test packages from `uv.lock`) and run `pytest`:

```powershell
uv run --frozen ty check
uv run --frozen pytest
```

Key test modules under `tests/`:

- `test_docs_and_mcp.py`: checks `docs/nav.json` schema, 1:1 `docs/zh-cn/` and `docs/en-us/` file parity, all relative Markdown links/images and GitHub-slug `#anchor` targets, UTF-8 without BOM, absence of raw HTML block tags in `docs/{zh-cn,en-us}/**`, and `src/maapetit/mcp.py` `read_manual` multi-file and single-file fallback paths.
- `test_i18n_integrity.py`: checks translation key parity across `interface.json`, `tasks/*.json`, `options/*.json`, and `resource/i18n/*.json`; the community-maintained `vi_vn.json` and client `vi-VN.ts` are exempt from strict key parity and only checked for orphan keys, placeholders, and stray Chinese text.
- `test_coastal_ai.py`, `test_fishing_and_gold.py`, `test_fishing_hardening.py`, `test_fishing_pr_nav_enhancements.py`, `test_fishing_stats.py`: tests `ort_ctypes` v2 session safety, golden-rim targeting, `M`-map coastal return, smooth 180-degree turns, and radiant catch dialogue parsing.
- `test_safe_eat_precheck.py`, `test_eat_and_popups.py`, `test_resident_assist.py`: food prechecks, popups and fishing resident-assist logic.
- `test_display_profiles.py`, `test_hdr_controller_compat.py`, `test_config_and_window.py`, `test_daily_clock.py`, `test_release_cache.py`, `test_personal_runtime_policy.py`: tests `16:9` / `16:10` viewport normalization, `custom+hwnd` HDR compatibility, release client cache validation, and local diagnostics and retired transport checks.

### 3. Frontend & Rust Client Checks

```powershell
# TypeScript typecheck + Vite production bundle (client/dist)
Push-Location client
pnpm install --frozen-lockfile
pnpm test
pnpm run build
Pop-Location

# Rust compile check & unit tests (including cross-platform crates/maapetit-core/src/hdr/ math tests)
Push-Location client/src-tauri
cargo check --locked
cargo test --locked
Pop-Location
```

`pnpm test` runs tests matching `tests/**/*.test.ts` as configured in `client/vitest.config.ts`. CI runs tests and builds in `client-checks`, and runs `uv run --frozen ty check` and pytest in `python-checks`. For docs changes, `preflight` also runs `test_docs_and_mcp.py` to check navigation, links and heading anchors in both languages.

## Personal Release Workflow

The personal workflow (`.github/workflows/personal.yml`) runs source, dependency, Python and web regression checks and builds the full Windows x64 portable package. Only an intentional release from the current main commit can publish the verified archive and SHA-256 checksums. No mirror synchronization is required. Local packaging uses `scripts/build.ps1 -Action Package -InstallerMode Skip`.
