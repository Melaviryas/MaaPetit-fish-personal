# 个人钓鱼版 Interface 与任务配置

v0.6.0 基于上游 MaaPetit v0.2.6-beta.8。根目录 `interface.json` 使用 MaaFramework ProjectInterface v2，声明控制器、资源目录、Python Agent、分组与导入文件。客户端与 MCP 以清单为准，不从旧配置补回任务。清单与分片都放在运行包根目录，不在 `resource/` 下。

## 分片与入口

| 分片 | 用途 |
| --- | --- |
| `options/GameKeys.json` | 游戏键位和普通对话保护 |
| `options/Runtime.json` | 失焦、电源、画面比例、镜头、推理、重连及角色位置校准 |
| `options/MacOSHost.json` | macOS 宿主选项 |
| `tasks/StartGame.json` | Windows / macOS 游戏启动前置 |
| `tasks/Fishing.json` | 五种钓鱼方案、抛竿瞄准标定、标定缓存清理 |
| `tasks/Presets.json` | 内置钓鱼方案 |
| `tasks/Exploration.json` | 常驻辅助配置 |

| 自动流方案 | 任务 ID | 执行节点 |
| --- | --- | --- |
| 海岸巡逻 | `fishing_coastal` | `MaaPetit_CoastalFishing` |
| 星空街市绕桥 | `fishing_bazaar_bridge` | `MaaPetit_BazaarBridgeFishing` |
| 鱼塘巡逻 | `fishing_inland_lake` | `MaaPetit_InlandLakeFishing` |
| 直线折返 | `fishing_summit` | `MaaPetit_PersonalRoute` |
| 环岛（实验） | `fishing_ring` | `MaaPetit_PersonalRoute` |

`fishing_summit` 是兼容 ID，指新版直线折返，不表示恢复旧「登峰」实现。个人方案的 `personalFishing` 必须随方案保存；参数缺失时原生队列不猜测路线。标定和清缓存是与钓鱼有关的独立操作，不是自动流方案。`MaaPetit_Exploration` 是常驻辅助专用入口，没有自动流卡片。支持自动对话、提竿、进食、跳跃、疾跑、钓鱼统计及手动打开络米足迹后的领取。

## 选项

- `task`、`pretask`、`preset`、`global_option` 和 `setting` 按清单导入顺序追加；`option` 按键合并，保持键唯一。
- `select` 按已选案例取 `pipeline_override`；`switch` 映射 `Yes`/`No`；`checkbox` 合并已选案例；`input` 配置输入校验，并将值代入覆盖结构。选中案例也可声明嵌套 `option`。
- 默认值、显示名称与覆盖节点取相应 JSON 源定义；`$key` 查 `resource/i18n/`。客户端单独维护六语菜单、帮助和统计文案。
- 自动流的显示分组为「通用设置／方案设置／高级参数」，分组不改变上游保留选项的值或执行路径。详见 [beta.8 对照](../../../client/tests/personalBeta8.test.ts) 与 [测试与日志模块](../../../releases/test-and-logs/INTEGRATION.md)。

## 本地边界

桌面与 WebUI 只运行支持的入口。MCP 可读本地钓鱼说明及配置；显式启用写配置后也只修改允许的本地配置项。诊断包与截图在本地生成，由用户决定是否分享。个人版桌面更新只读固定个人仓库，经两次确认安装新版。项目清单不得指定更新源或启用诊断上传。

开发时运行 `python scripts/release.py check` 核对选项标签、导入、资源和打包边界。
