# MaaPetit-fish-personal 更新日志

本个人版由 [Melaviryas](https://github.com/Melaviryas) 基于 [MaaPetit v0.2.6-beta.4](https://github.com/architect9331/MaaPetit/tree/v0.2.6-beta.4) 的代码维护，v0.5.2 在保留个人版基础的同时选择性同步上游 [v0.2.6-beta.5](https://github.com/architect9331/MaaPetit/releases/tag/v0.2.6-beta.5) 与 [v0.2.6-beta.6](https://github.com/architect9331/MaaPetit/releases/tag/v0.2.6-beta.6) 的钓鱼改动。原版客户端、图像识别、钓鱼和导航工作归功于 **architect9331 和 MaaPetit 的贡献者**，本分支沿用 AGPL-3.0-only 许可。上游发布内容见 [MaaPetit 更新日志](https://github.com/architect9331/MaaPetit/blob/main/CHANGELOG.md)；以下只记录个人版实际交付的变更。

## v0.5.2（正式发布）

- 原版单白线鱼塘接入上游四类分割及配套单线规划，兼容原有的鱼塘设置；海岸巡逻同步 beta.6 的转向、码头绕行和本地诊断统计改动。
- 新增右侧单线折返测试方案。平地沿行进方向右线扫同侧鱼塘，过梯回中，双 T 对齐后切换返程右线；保留原经典双侧折返和环岛入口。

- 合并运行与调试日志入口，支持单栏或左右并排，可最大化一栏后恢复并排；本轮和前一轮共用一个选择。
- 日志可分别复制、清空和导出 TXT；诊断 ZIP 同时包含运行与调试日志，两份 TXT 和 ZIP 共享导出时间。
- 增加打开日志文件夹按钮。便携包构建会校验 ZIP 内的更新日志与仓库根目录完全一致。

[发布与下载](https://github.com/Melaviryas/MaaPetit-fish-personal/releases/tag/v0.5.2)

## v0.5.1（正式发布）

- 改善直线折返 B 站的换排判断，等待 B 站时走路，调试日志记录换排和停靠依据。
- 增加夜间双亮窄线兜底；连续楼梯仍有前进证据时，断线保护最多额外延长 5 秒，保留无位移保护。
- 直线折返和环岛循环新增可配置的异常恢复。默认重试一次，可关闭或设置 1–5 次；不覆盖手动暂停，不清空本轮统计。
- 通用设置分组，保留原终点确认参数。[发布与下载](https://github.com/Melaviryas/MaaPetit-fish-personal/releases/tag/v0.5.1)

## v0.5.0（仅本地测试）

- 直线折返改为固定镜头分站钓鱼，增加双 T 终点复核。
- 新增实验性顺时针环岛循环。

## v0.4.3（仅本地测试）

- 登峰巡逻新增终点减速折返、同排靠岸与回中复查。
- 交付移动测试模式、独立日志、标注截图、可脱离主窗口的检测预览及悬浮窗设置。

## v0.4.2（仅本地测试）

- 增加鱼塘和登峰检测预览、悬浮窗隐藏按钮。
- 调整登峰靠岸复核、同侧重试及双线回中。

## v0.4.1（仅本地测试）

- 登峰巡逻增加独立终点识别、回中后对侧复查与诊断导出。
- 优化方案切换、共享日照设置与本轮钓鱼悬浮统计。

## v0.4（正式发布）

- 交付个人钓鱼工作区，保留定点、海岸、原版鱼塘和星空街市绕桥，停用上游自动更新。
- 支持独立方案、共享停止条件、多方案排序与复制、定时运行和 TXT 导入导出。
- 新增实验性双白线登峰巡逻，使用双排 T 终点和有时限的楼梯断线恢复；开放鱼塘候选、抛距与靠岸参数。[发布与下载](https://github.com/Melaviryas/MaaPetit-fish-personal/releases/tag/v0.4)
