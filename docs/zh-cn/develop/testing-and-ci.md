# 测试、CI 与发布

本文汇总本地静态校验、单元测试、前后端编译检查命令，以及 GitHub Actions 持续集成、自动化发版、增量更新补丁与备用镜像同步机制。

## 本地测试与校验命令

提交代码前，建议在仓库根目录依次执行以下检查。

### 1. 源码清单与模型锁校验（`release.py check`）

```powershell
uv run --frozen python scripts/release.py check
```

该脚本在数秒内完成 8 项完整性核对：

1. `uv.lock` 与 `pyproject.toml` 保持同步（`uv lock --check --offline --no-cache`）。
2. `client/package.json`、`client/src-tauri/tauri.conf.json` 与 `client/src-tauri/Cargo.toml` 三处客户端版本号完全一致。
3. `build/resource-models.lock.json` 中记录的 3 个 PP-OCRv6 small 文件（`det.onnx`、`rec.onnx`、`keys.txt`）字节大小与 SHA-256 均未篡改。
4. `interface.json` 的全部 `import` 分片文件与 `languages` 语言包文件在磁盘上均存在。
5. `changelog.d/` 目录下的全部更新日志碎片文件名符合 `<简短标识>.<feat|opt|fix|refactor|docs>.md` 且仅包含非空单级 `- ` 条目。
6. 纳入公开源码范围的所有 `.json` 文件（排除采用 JSONC 语法的 `tsconfig*.json`）均可被严格解析。
7. 所有 `.py` 源文件均可通过 `compile()` 语法编译检查。
8. 单个公开源文件体积均小于 GitHub `100 MiB` 限制，并将最终公开文件列表写入 `.build/source-files.txt`。

### 2. Python 单元测试套件（`pytest`）

```powershell
# 跑全量测试套件（uv 会按 .python-version 与 uv.lock 自动同步环境）
uv run --frozen ty check
uv run --frozen pytest

# 单独跑某一个测试模块（如文档与 MCP 契约测试）
uv run --frozen pytest tests/test_docs_and_mcp.py -v
```

`uv sync --frozen` 会一次性安装全部锁定的运行时与测试依赖（包含 `numpy`、`opencv-python` 与发版卡片单测所需的 `pillow`）。`tests/` 目录覆盖以下核心领域：

- **视觉、钓鱼与寻路**：`test_coastal_ai.py`（`ort_ctypes` 探测与空指针防护）、`test_fishing_and_gold.py`、`test_fishing_hardening.py`、`test_fishing_pr_nav_enhancements.py`（`M` 图定位返海与平滑掉头）、`test_fishing_stats.py`、`test_eat_and_popups.py`、`test_safe_eat_precheck.py`。
- **前后台控制、画面与 HDR 兼容**：`test_config_and_window.py`、`test_display_profiles.py`（16:9 与 16:10 视口）、`test_hdr_controller_compat.py`、`test_resident_assist.py`、`test_daily_clock.py`。
- **多语言、文档导航与发布链路**：`test_i18n_integrity.py`（社区维护的 `vi_vn.json` 与客户端 `vi-VN.ts` 不做严格键集校验，仅检查孤立键、占位符与残留中文）、`test_docs_and_mcp.py`、`test_release_cache.py`、`test_personal_runtime_policy.py`。

### 3. 前端类型检查与生产构建

```powershell
cd client
pnpm install --frozen-lockfile
pnpm test
pnpm run build
```

`pnpm run build` 先运行 `tsc` 执行全量 TypeScript 类型检查，再运行 `vite build` 验证前端打包产物。

### 4. Rust 宿主编译检查与单测

```powershell
cd client/src-tauri
cargo check --locked
cargo test --locked
```

`client/src-tauri/crates/maapetit-core/src/hdr/` 中的色调映射参数计算、客户区裁剪和四级错误退避状态机均提供脱离窗口环境的纯 Rust 单元测试。

`pnpm test` 按 `client/vitest.config.ts` 的配置运行匹配 `tests/**/*.test.ts` 的测试。CI 的 `client-checks` 运行前端测试与构建，`python-checks` 运行 `uv run --frozen ty check` 和 pytest。文档改动还会在 `preflight` 运行 `test_docs_and_mcp.py`，核对双语文档的导航、链接与锚点。

## 个人版发布工作流

`.github/workflows/personal.yml` 跑源码、依赖、Python 和前端回归，并构建 Windows x64 完整便携包。只有主分支当前提交可出版经过验证的 ZIP 和 SHA-256 校验值，不同步到镜像。可用 `scripts/build.ps1 -Action Package -InstallerMode Skip` 在 Windows 本机打包。
