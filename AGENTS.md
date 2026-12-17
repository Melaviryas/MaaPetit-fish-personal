# AGENTS.md

## 个人钓鱼分支维护约定

- 单白线／两侧／沿途找鱼／自然尽头／距离检测是直线折返的上游对照预设。使用已发布的 beta.8 鱼塘核心与默认值，不把上游 main 未发布改动混入。其他路线组合及原版鱼塘入口不变。
- 木梯通行在方案设置，默认开启，仅步行。关闭木梯且采用默认参数时行为应与上游对照相同。短平台不能凭识别到一帧白线就续时；须确认前进且保留整段限时，停止必须释放输入，不实现地形跳跃。
- 上游设置全量分类。新默认不覆盖已保存的配置；高级参数应能按方案保存、恢复，并可追踪实际生效值。测试日志区分等待导航、未检出、被筛除、抛竿和收线终态，测试不写统计。记录设置弹层避开桌面标题栏。

- v0.6.2-pre.2 仅允许本地 Windows x64 主窗口管理声明式扩展。包只含一个 manifest.json；仅恢复 beta.8 中的离线肥料计算，禁止通过扩展执行代码、联网、控制游戏、改宿主或追加自动流。不得通过改包新增能力。新能力须先审查宿主实现、数据契约与兼容范围。
- 启动仅检查 config/extensions/registry.json，不扫描外部目录。交互式导入预览须绑定原始字节与版本快照；写入须加全局空闲锁并原子替换。按稳定 ID 维护启停、版本和独立数据，不兼容时隐藏入口并保留数据。卸载先移除入口，默认保存数据；只有显式选择并第二次确认才可清理该 ID，不可连带清理其他扩展、统计、旧目录或原 ZIP。
- 便携包由 scripts/release.py 在 resource/extensions/ 生成 npk.zip，纳入清单。测试真实 ZIP、保存重开、停用、更新、卸载、重装、取消清理、范围隔离、异常包和链接拒绝。离线测试不能替代实际 Windows 验收。

- v0.6.2-pre.1 仅在 Windows x64 本地桌面主窗口接入个人仓库更新。只可访问固定个人 Releases 及其 HTTPS 附件。启动仅查元数据；下载前要求真实两次确认、严格升版、全局空闲锁、重新确认远端版本及附件摘要。不得恢复上游更新、任意 URL/路径、远程接口、进程插件、自动执行或静默覆盖。
- 先验 GitHub 两项附件摘要、SHA256SUMS、ZIP 路径和逐文件清单，再把白名单用户数据复制到全新的同盘暂存目录。只允许并排安装，原目录只读；不可复制锁、启动指令和通知授权。只有明确的无差异未签名个人构建可静默，绝不伪造官方状态。
- 预发布由 版本对应的 personal-v…（当前 personal-v0.6.3-pre.1） 对应分支只构建。先独立回归，再复核准确提交和 CI 产物。获批后只允许把同一提交快进 main。发布作业复用相同 SHA 的原工件，校验版本及清单，并等待 main CI 成功。仅允许预发布，不得替换正式版 Latest。

- v0.6.1 单独允许 beta.8 的 auto_cook、识别和十张依赖模板。只从独立页面运行，禁止追加到队列、常驻辅助或自动流。复用全局运行锁，失焦立即停止。每锅一轮，自定义必须是 1 至 2147483647 的整数。保留双帧复核、调量后复核和本地截图，禁止恢复上传。
- 禁止通过做菜写入、重命名、迁移或重置 config/fishing_stats/default.json 及 CN 子账本。仅使用临时副本验收。Windows 包检查在一次性解压目录运行，发布前等待同提交 CI，发布后重新下载核对标签和 SHA256SUMS。

- v0.6.0 以 architect9331/MaaPetit v0.2.6-beta.8（04b7c36ac6347f428158c8e4167f56680c55b180）为基线。保留个人仓库历史与上游署名。升级时先对比海岸、绕桥、鱼塘及共享模型，再逐项接入新配置、按钮和默认值；不要用旧版整页覆盖新行为。
- 只有海岸、星空街市绕桥、鱼塘、直线折返、环岛（实验）五种自动流。主测单白线／两侧或仅右侧／无／无／距离检测，次测双线、+、= 和环岛。历史路线见 releases/legacy-routes.md。上游设置 → 调试与个人测试保持独立。不要回挂已移除的非钓鱼动作、数据、工作台、MCP 菜单、HTTP 路由和辅助开关。共用白线几何、饥饿处理、络米足迹及只读诊断不等同于独立方案。
- 个人界面用通用设置、方案设置、高级参数三栏。新增设置要测首次默认、修改、保存重开、执行下发；开启／关闭悬浮窗须双入口同步。不得重新启用上游更新或反馈。
- 测试与日志分为模块和宿主适配，参考 releases/test-and-logs/INTEGRATION.md。仅检测禁止输入和抢焦点；仅巡逻需可随时停止，按墙钟最多 600 秒并释放输入。测试不抛竿、不写统计。诊断、截图、配置、TXT 和 ZIP 共用轮次 ID。
- 验证全新安装、两次导入、重开、手停、失败后上轮查看、同轮导出。分别说明自动测试、Windows 构建及游戏内实测情况。不要把模拟等同实机。
- 同步 README.md、CHANGELOG.md、changelog.d、releases/v版本.md、根目录唯一的 ver版本.txt（旧版移入 releases/versions/）、界面及客户端版本、scripts/release.py 源码清单和 .github/workflows/personal.yml 的版本门禁。不发布用户配置、日志、截图或凭据。发布需用户明确授权。

## 目录结构

- `src/maapetit/`：Python 3.12 包（`paths.py`、`mcp.py` 及 `agent/` 视觉、动作、常驻辅助、寻路、ONNX 推理）。
- `client/src/`：React 19 + TypeScript + Vite + Zustand 前端（桌面与局域网 Web 共用）。
- `client/src-tauri/`：Rust Tauri 2 宿主（`mxu` -> `MaaPetit.exe`），含 HDR 色调映射（`src/hdr/`）、鼠标守护与 Axum Web 服务。
- `interface.json`、`tasks/`、`options/`、`resource/`：MaaFramework ProjectInterface v2 清单、Pipeline、模板/模型与 `resource/i18n/` 双语字典。
- `ai/`：随发行包分发给用户的公开 MCP 工具与引导技能。
- `docs/`：`zh-cn/` 与 `en-us/` 1:1 镜像文档、`images/` 共享截图与 `nav.json`。
- `changelog.d/`、`build/`、`scripts/`、`tests/`、`licenses/`：更新日志碎片、依赖/模型锁、校验打包脚本、离线单测与许可。

## 校验与测试命令

按改动范围运行对应离线检查（与 `.github/workflows/ci.yml` 对齐）：

```bash
# 必跑：清单、版本号、锁文件、JSON/Python 语法与 OCR 模型哈希
uv run --no-project python scripts/release.py check

# Python 改动（src/、scripts/、tasks/、options/、resource/、tests/）
uv sync --frozen
uv run --frozen ty check
uv run --frozen pytest -v

# 文档 / MCP 改动（docs/、README*、ai/、src/maapetit/mcp.py）
uv run --frozen pytest tests/test_docs_and_mcp.py -v

# 前端改动（client/src/）
pnpm --dir client install --frozen-lockfile
pnpm --dir client run build
pnpm --dir client test

# Rust 改动（client/src-tauri/）
cargo check --manifest-path client/src-tauri/Cargo.toml --locked
cargo test --manifest-path client/src-tauri/Cargo.toml --lib --locked
```

## 项目硬约束

- **版本号与锁文件**：日常 PR 不修改 `interface.json` 版本号，也不修改三处需保持同步的客户端版本号（`client/package.json`、`client/src-tauri/Cargo.toml`、`client/src-tauri/tauri.conf.json`）。更新 Python 依赖须同步 `uv.lock`，且不向 `[project].dependencies` 引入 `onnxruntime`、`torch` 等重型推理包（推理经 `ort_ctypes.py` 复用 `maafw/onnxruntime_maa.dll`）；更新 `resource/model/ocr/` 须同步 `build/resource-models.lock.json` 与 `THIRD_PARTY_NOTICES.md`。
- **配置兼容**：不要重命名 `tasks/*.json`、`options/*.json` 中已发布的 `name` 键名，避免破坏用户本地 `config/mxu-MaaPetit.json`。
- **前端界面验收**：改动涉及 `client/src/` 前端代码时，提交 PR 必须附上打包构建后的实际界面截图（含受影响页面的亮/暗主题或关键交互状态）。
- **Agent 运行边界**：新增 `@agent_action` / `@agent_recognition` 模块必须在 `src/maapetit/agent/main.py` 显式导入；禁止长阻塞 `time.sleep` 或吞掉 `TaskStopped`；键鼠操作统一经 `Runtime`（配合 `mouse_guard`），按键用逻辑名，坐标兼容 16:9 与 16:10。
- **双语与文档镜像**：修改 `$` 文案须同步 `resource/i18n/zh_cn.json` 与 `en_us.json`；`docs/zh-cn/` 与 `docs/en-us/` 保持 1:1 路径镜像并维护 `docs/nav.json`，文档正文禁用原始 HTML 标签。
- **更新日志**：用户可见改动或需署名的内部重构在 `changelog.d/<slug>.<feat|opt|fix|refactor|docs>.md` 新增独立碎片（单级 `- ` 列表，无标题）。准备个人版发布时，依据碎片、提交、交付和发布记录更新根目录 `CHANGELOG.md`；不复制上游发布条目，不编日期或链接。便携 ZIP 必须包含根目录同字节的个人版更新日志。
- **隐私与仓库卫生**：游戏截图与诊断图入库/保存前必须遮黑右下角玩家 UID（代码中调用 `diagnostics.diagnostic_image(frame, full_frame=True)`）；禁止提交 `.build/`、`artifacts/`、`config/`、`logs/`、`debug/`、密钥、本机路径及个人本地 AI 配置文件（如 `AGENTS.override.md`、`CLAUDE*.md`、`.cursor/`、`.mcp.json` 等）。

## 深入文档

- 系统架构与隐私边界：`docs/zh-cn/develop/architecture.md`
- 本地构建与打包：`docs/zh-cn/develop/build.md`
- Agent 扩展与运行约定：`docs/zh-cn/develop/custom-agent.md`
- Interface / Pipeline / MCP 协议：`docs/zh-cn/protocol/README.md`
- 测试、CI、贡献与文档规范：`docs/zh-cn/develop/testing-and-ci.md`、`docs/zh-cn/develop/contributing.md`、`docs/zh-cn/develop/documentation-guidelines.md`

### 发行、隐私与诊断边界

个人版只在桌面端按上面的个人版协议检查和安装。不得恢复原版更新、静默安装或错误／崩溃报告、截图上传。旧版 PI 与配置字段不得重开这些通道。本地「测试与日志」、完整性复核、失败截图及诊断包不受影响。Windows 便携包由 personal.yml 构建；自动化回归不等于实机验证。
