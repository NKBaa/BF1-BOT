# BF1-BOT

由 NKBaa 制作的《战地 1》v0.4 离线人机插件 Windows 客户端。向插件原作者 Misaka_Mikoto_01 和桌面界面设计参考 icarusky 致敬。

## 使用

1. 启动客户端，在「模式切换」中选择《战地 1》安装目录。
2. 在线下载插件，或导入 `BF1BOT_5161504_Alpha_v0.4.zip`，再选择离线人机模式。
3. 在概览页启动游戏，进图后可用 `!setbot xx` 设置人机数量。也可在联机服务器页选择并直连。

修改设置后点击「保存设置」，状态显示「已保存 · 下次启动生效」。启动前会保存当前修改。首页「官方登录」通过 Steam 或官方 bf1.exe 唤起登录，需先切换为正版在线模式。

切换到正版在线模式前请退出游戏。客户端保留个人配置、`BF1Offline.db` 及备份。建议把客户端安装在与游戏相同的磁盘，以便快速移动寻路数据。Windows 桌面模式需要 Microsoft Edge WebView2 Runtime。

## 可配置功能

- 玩家与语言包含离线昵称与游戏语言。
- 战场与人机包含数量、匹配模式、30/60Hz、刺刀冲锋与寻路保护。服务器页管理私服 IP、端口及直连。
- 装备与进度包含全解开关、Rank 进度工具和高级兼容字段。原插件将 `XPPerRank`、`MaxRank` 标记为 Alpha 残留设置，v0.4 不使用它们，客户端支持保留与修改。
- 画面与性能包含窗口模式、帧率上限、FPS 显示与 DX12。
- 存档与工具包含备份、恢复、重置、配置文件与授权缓存管理。

下拉控件与展开菜单统一采用深色 WinUI 样式，支持键盘操作。设置先保留为草稿，点击「保存设置」提交。

## 开发与构建

```powershell
python -m pip install -r requirements.txt
python main.py
powershell -ExecutionPolicy Bypass -File installer/build_client.ps1
```

`dist/BF1-BOT/` 包含独立客户端。`release/BF1-BOT-Setup-v1.0.3.exe` 是单文件安装包。在线插件资产位于 [BF1-BOT-Plugins Release](https://github.com/NKBaa/BF1-BOT-Plugins/releases/tag/v0.4-alpha)。

## 增量资源补丁

ZIP 根目录的 `patch_manifest.json` 包含 `version`、可选的 `base_version` 和 `files`。`files` 将 `webui/index.html`、`webui/style.css`、`webui/app.js`、`webui/bg_bf1.jpg`、`data/v04_notes.txt` 或 `CHANGELOG.md` 的相对路径映射到各自的 SHA-256。发布远端补丁时，仓库根目录的 `update_manifest.json` 还需提供 `patch.url`、`patch.size`（字节）和 `patch.sha256`。可执行程序与后端升级通过新版本安装包交付。
