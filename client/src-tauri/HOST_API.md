# 个人钓鱼版的宿主接口

本页列出当前个人版桌面和 WebUI 使用的主要本地接口。桌面入口以 [Tauri 命令注册表](src/commands/mod.rs) 为准；浏览器入口以 [配对和业务路由](crates/maapetit-web/src/lib.rs) 及 [任务与截图路由](crates/maapetit-web/src/maa/mod.rs) 为准。下方不是完整清单。HTTP 路径省略 `/api` 前缀。

| 用途 | 主要桌面命令 | 主要 Web 方法与路径 |
| --- | --- | --- |
| 获取钓鱼项目与资源 | `read_local_file`、`maa_load_resource` | `GET /interface`、`GET /assets/project` |
| 保存自动流与公共配置 | `read_config`、`save_config`、`config_backups` | `GET /config`、`PUT /config`、`GET /config/backups` |
| 连接游戏窗口 | `maa_find_win32_windows`、`maa_connect_controller` | `GET /maa/windows`、`POST /maa/instances/:id/connect` |
| 开始、停止与查看历史 | `maa_begin_manual`、`maa_prepare_saved`、`maa_start_tasks`、`maa_stop_task`、`run_history` | `POST /maa/instances/:id/tasks/begin`、`POST /maa/instances/:id/prepare`、`POST /maa/instances/:id/tasks/start`、`POST /maa/instances/:id/tasks/stop`、`GET /runs` |
| 游戏画面与本轮日志 | `maa_post_screencap`、`get_all_logs`、`export_logs` | `POST /maa/instances/:id/screenshot`、`GET /logs` |
| UID 与渔获统计 | `get_account_state`、`get_fishing_stats`、`clear_fishing_stats`、`delete_stats_account` | `GET /account-state`、`GET /fishing-stats`、`POST /fishing-stats/clear`、`POST /stats-accounts/delete` |
| 本地完整性诊断 | `get_integrity_status`、`recheck_integrity` | `GET /diagnostics/integrity`、`POST /diagnostics/integrity/recheck` |
| 配对与会话 | `pair_web`、`web_sessions`、`revoke_session` | `GET /heartbeat`、`GET /sessions`、`POST /sessions/revoke` |
| 个人钓鱼悬浮窗 | `sync_fishing_overlay`、`get_fishing_overlay_config`、`open_personal_window` | 桌面专用 |

## 配置和运行边界

- 配置快照有 `revision`；保存时带上已知版本，发生冲突就重新读取。凭据不得随浏览器快照返回。局域网配对仅向受信任的设备开放。
- 游戏控制的入口与资源在宿主校验。开始任务时宿主生成 `run_id`，此后的任务准备、开始、取消与停止引用同一轮。浏览器关闭不等于停止已提交的任务。
- 「仅检测」只读取画面；「仅巡逻」可移动角色但不抛竿、不写渔获统计。测试与正式运行的日志、截图和诊断按轮次区分。
- `GET /account-state` 只返回钓鱼所需的 `account_key` 和 `uid`。钓鱼统计独立存储，旧功能的数据不是统计接口的输入。
- 诊断在本地查看或导出。软件分发通过个人版发布页手动下载，宿主没有软件更新安装接口。
