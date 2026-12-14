# BF1-BOT 开发规格说明书（AI 编码落地版）

## 1. 项目概览与约束

- **软件名称**：`BF1-BOT`
- **制作署名**：`NKBaa`
- **致敬信息**：
  - `BF1BOT` 离线人机补丁原作者：`Misaka_Mikoto_01`
  - 原版桌面客户端 UI 设计参考：`icarusky`（`https://github.com/icarusky1/BF1Bot-AI-Enhanced`）
- **代码仓库**：`https://github.com/NKBaa/BF1-BOT`（公开）
- **分卷插件仓库**：`https://github.com/NKBaa/BF1-BOT-Plugins`（公开，Release Tag `v0.4-alpha`）
- **目标产物**：
  - 独立桌面客户端 `BF1-BOT.exe`（基于 Python + PyWebView EdgeChromium + PyInstaller，零 Python 运行时依赖）
  - 单文件 `.exe` 安装包 `BF1-BOT-Setup-v1.0.0.exe`（由 Inno Setup 6.7.3 编译，仅打包轻量客户端，约 35–45 MB；安装时将工作目录释放至用户选定路径，2.86 GB 插件通过应用内在线下载或本地 `.zip` 导入部署）

---

## 2. 技术栈与运行环境

- **宿主框架**：Python 3.14 + `pywebview`（EdgeChromium WebView2）+ 标准库 `ThreadingHTTPServer`
- **打包工具链**：`PyInstaller`（`--onedir` 单目录构建，再由 `Inno Setup 6` 编译为单文件安装包）
- **窗口规格（1:1 复刻参考项目）**：
  - 窗口标题：`BF1-BOT`
  - 初始宽高：`1080 × 740`，最小尺寸：`940 × 640`
  - 无边框窗口：`frameless=True, easy_drag=False, background_color="#1C1C1C"`
  - Python 暴露给前端的 `window.pywebview.api` 接口：`win_minimize()`、`win_toggle_max()`、`win_close()`、`open_external(url)`
  - 通过 `.pywebview-drag-region` 实现顶部标题栏拖动

---

## 3. 新版插件 `5161504 Alpha v0.4` 接口基线

插件源压缩包 `BF1BOT_5161504_Alpha_v0.4.zip`（`2,857,017,200` 字节，SHA-256：`BA2BE4B5E1D594FDB5FB1370EA869C4E748D108A280D93C86AE7A59BD266BC14`）包含以下 7 个文件：

| 文件名 | 字节大小 | SHA-256 | 说明 |
| :--- | ---: | :--- | :--- |
| `bf1_no_drm.exe` | 61,269,352 | `9191665B7E8221E9FFD759A5474AB75F68D5E421C8AD3F7A03B574E92CEE3373` | 离线/联机启动主程序 |
| `dinput8.dll` | 8,683,024 | `B5D2334E66AA25A8F854F5CFA7F7D63EA49AA100FC20216C0E8E22DF6A035583` | 主插件 DLL（Themida 加壳，无外挂导出接口） |
| `2042LSX.dll` | 8,328,704 | `08D08E7604D956DAF9A33715120A3C3A86460C8AD8736AEC63824E3F5C805D7B` | .NET LSX 授权仿真服务（支持 `EAGameLocale` 等环境变量） |
| `navigation.bf1pack` | 2,820,488,845 | `5096C6439AAD591C170ACBB1F1609A4E6C04B71448AEA654F40F5F06DB73CC90` | 寻路数据大包（~2.63 GB，切换模式务必采用同盘移动） |
| `config.txt` | 360 | `F359BA8B76D3DC745967EDB3312FCD07866F0FD2E8462F7686C036DFF9C1CBDF` | 插件主配置文件 |
| `_JoinServer.bat` | 50 | `D4A9129171DA4FDEA0C917650388039E3B5EFA8C52536153DE4E06EBDE9AB8E0` | 联机启动脚本（`bf1_no_drm.exe -Client.ServerIp 172.19.163.2:25200`） |
| `_说明.txt` | 3,016 | `FCA4142ABAAEB6236CB7EC9C9316DD45711275C86267D5CE77D0511978EED298` | 中文说明与更新日志 |

### 3.1 `config.txt` 完整结构与字段约束

```ini
[Player]
#是否启用全解
UnlockAll=1
#游戏内id
Name=Misaka_Mikoto_01

#默认匹配模式
[Match]
Mode=Conquest0

[Bots]
#人机数量
Count=0
#允许人机使用刺刀
BayonetCharge=1
#别动
ManualGroundRoute=1

#没用，当时折腾alpha版的残留设置
[Progression]
XPPerRank=10000
MaxRank=100

[Network]
Enable60Hz=0
```

- **解析/写入要求**：必须实现保留注释与分区结构的原地更新算法，禁止破坏 `#` 注释和 `ManualGroundRoute=1` 等字段（`ManualGroundRoute` 仅在 UI 提供锁定查看或带二次确认解锁提示，默认锁定为 `1`）。
- **无 EA 账号验证**：v0.4 不再需要 `EA_email`、`EA_password` 与 `_FUCK_EA_App.reg`，跳过 409 冲突。

### 3.2 其他可用的底层有效接口（需全部集成至客户端）

1. **进程命令行接口**（来自 `bf1_no_drm.exe`）：
   - `-Client.ServerIp <IP>:<Port>`：直连指定联机服务器
2. **LSX 环境变量接口**（来自 `2042LSX.dll` 启动进程 env 注入）：
   - `EAGameLocale`：游戏界面语言，支持 `zh_TW`（繁体中文，默认）、`zh_CN`（简体中文）、`en_US`（英文）
3. **Frostbite 引擎 `user.cfg` 接口**（读写位于《战地 1》根目录的 `user.cfg`）：
   - `PerfOverlay.DrawFps 1/0`（局内右上角 FPS 显示）
   - `GameTime.MaxVariableFps <number>`（帧率上限，0 为不限）
   - `GstRender.Dx12Enabled 0/1`（DirectX 12 开关）
   - `Window.FullscreenMode` / 无边框建议提示
4. **本地进度与缓存文件管理**（位于《战地 1》根目录）：
   - `BF1Offline.db`（v0.4 Rank 进度数据库）：支持在 UI 一键备份至客户端 `backups/db_backups/`、从备份还原、以及重置进度
   - `license_cache.txt`：支持查看状态与一键清理

---

## 4. UI 1:1 复刻与 5 页面功能规范

视觉规范必须 **100% 沿用** 参考项目 `BF1Bot-AI-Enhanced` 的 WinUI 3 Dark Mica 样式系统：
- 色彩变量：`--bg-base: #1C1C1C`、`--bg-rail: #1A1A1A`、`--bg-card: #272727`、`--accent: #60CDFF`、`--launch-steel: #2E6684`、`--launch-green: #1E7E4A`
- 布局结构：`34px` 顶部无框标题栏 + `56px` 左侧极简图标栏（5 个导航图标 + 底部进程状态圆点 + 更换壁纸按钮）+ 主内容视口 + 底部默认折叠的 `log-drawer` 运行日志抽屉 + 全屏背景图层 `bg_bf1.jpg`（仅概览页展示）+ Toast 与居中模态框。

### 4.1 Page 1：概览页（`page-overview`）

- **顶部 Hero**：主标题 `BATTLEFIELD 1`，副标题 `OFFLINE AI · v0.4 · <当前状态>`。
- **左下玻璃卡片 1 · 战场规模预设**（1:1 复刻原「难度预设」5 段控件 + `?` 弹窗说明）：
  - 5 段按钮映射为战场规模与规则预设，点击即写入 `config.txt` 并持久化当前选中状态：
    1. `轻量`：`Count=24, BayonetCharge=1, Enable60Hz=0`
    2. `标准`：`Count=64, BayonetCharge=1, Enable60Hz=0`
    3. `大战场`（默认推荐）：`Count=128, BayonetCharge=1, Enable60Hz=0`
    4. `刺刀混战`：`Count=64, BayonetCharge=1, Enable60Hz=0`（强化提示可配近战玩法，保留独立预设槽位）
    5. `极限 60Hz`：`Count=255, BayonetCharge=1, Enable60Hz=1`
- **左下玻璃卡片 2 · 玩家与启动配置**（1:1 复刻原「账号登录」双行紧凑玻璃卡片）：
  - 头部标题：`玩家与启动`，右侧保留幽灵链接按钮 `局内指令说明`（点击弹出模态框，展示 `!setbot xx`、Q 键标记、无线电医疗/弹药响应、RSP 私服等 v0.4 指南）。
  - 第一行：左侧输入 `[Player] Name`（游戏昵称），右侧切换分段开关 **启动方式切换**（`本地离线` ⇄ `官方登录`，通过 Steam / EA app 完成官方账号登录）。
  - 第二行：快捷开关 `全解装备 (UnlockAll)` + `保存` 按钮。
- **右下角主行动胶囊**：
  - 未运行游戏且未部署插件时：提示并引导前往「模式切换」安装/部署插件。
  - 未运行游戏且为「本地离线」模式：钢蓝胶囊 `一键启动游戏`（启动 `bf1_no_drm.exe`）。
  - 未运行游戏且为「官方登录」模式：显示 `官方登录并启动`，Steam 安装使用 `steam://rungameid/1238840`，其他安装使用官方 `bf1.exe`。需要正版在线模式，私服直连保留在服务器页。
  - 游戏运行中：绿色呼吸灯胶囊 `游戏运行中` + 次级胶囊 `安全关闭游戏`。

### 4.2 Page 2：控制台页（`page-console`）

- 顶部保留 WinUI 分段标签：`常规控制` | `使用指南`；右侧提供 `保存设置`、`恢复推荐` 和常驻保存状态。修改先保留为草稿，保存失败与切页保留输入，启动前保存草稿。
- **子标签 1 · 常规控制**（3 组 `.group-card` 暗色卡片）：
  - **卡 1 · 战场规模与核心参数**：
    - `Bot 数量` 滑动条（`0–255`）+ 数字步进框，绑定 `[Bots] Count`（提示：设为 `0` 时进入地图后可使用 `!setbot xx` 动态添加）。
    - WinUI 开关网格：
      - `全解武器与配备 (UnlockAll)`（关闭即启用 Rank 渐进解锁）
      - `人机刺刀冲锋 (BayonetCharge)`
      - `60Hz 服务器刷新率 (Enable60Hz)`
      - `地面寻路保护 (ManualGroundRoute)`（默认开启并加保护说明）
  - **卡 2 · 匹配模式、语言与画质接口**：
    - 默认匹配模式下拉框（`[Match] Mode`）：`Conquest0`（征服）、`Breakthrough0`（行动/突破）、`BreakthroughLarge0`（大型行动）、`Domination0`（抢攻）、`Rush0`（突袭）、`TeamDeathMatch0`（团队死斗）、`Possession0`（战争信鸽）、`AirAssault`（空中突击）。
    - 游戏语言下拉框（注入 `EAGameLocale`）：`zh_TW`、`zh_CN`、`en_US`。
    - `user.cfg` 画质与性能开关：`显示实时帧率 (PerfOverlay.DrawFps)`、`启用 DX12 (GstRender.Dx12Enabled)`、`帧率上限 (GameTime.MaxVariableFps)`。
  - **卡 3 · 进度存档与快捷工具**：
    - `BF1Offline.db` 管理：`备份当前进度`、`恢复进度备份`、`重置 Rank 存档`（需确认弹窗）。
    - 快捷工具：`打开游戏目录`、`用记事本打开 config.txt`、`清理 license_cache.txt`。
- **子标签 2 · 使用指南**（1:1 复刻原「战术图谱」4 步卡片 + 底部说明卡）：
  - 4 张步进卡片分别说明：`01 解压与部署`、`02 !setbot 调人`、`03 Rank 与全解切换`、`04 联机与 RSP 私服`。
  - 底部大卡片展示 `_说明.txt` 中的重要注意事项（如泽布吕赫征服与行动路径暂未放出等）。

### 4.3 Page 3：模式切换与插件管理页（`page-mode`）

- **顶部目录条**：自动探测 Steam / EA App / Origin 的《战地 1》目录，支持手动 `更改目录`；右侧显示健康状态徽章（`v0.4 已就绪` / `在线纯净态` / `插件未下载` / `存在旧版残留`）。
- **插件获取区（新增：在线分卷下载 + 本地导入）**：
  - 当客户端本地 `payload_v04/` 未就绪时，显示进度条与操作卡片：
    - `在线下载插件 (2.86 GB)`：从 `NKBaa/BF1-BOT-Plugins` Release `v0.4-alpha` 拉取 `plugin_manifest.json` 及 `.001`、`.002` 分卷（支持内置国内镜像 `https://ghfast.top/`、`https://gh-proxy.com/` 与 GitHub 直连自动回退），逐卷校验 SHA-256 后自动合并、校验总包哈希并解压至客户端 `payload_v04/`（建议提示客户端安装在与游戏同盘符）。
    - `导入本地压缩包`：弹出文件选择框选取本地已有的 `BF1BOT_5161504_Alpha_v0.4.zip`，校验 7 个文件完整性后直接释放到 `payload_v04/`。
- **旧版残留与冲突隔离条**：扫描游戏目录中旧版 `BF1OFFLINE.exe`、`bf1bot.dll`、`bf1bot_tweaks.ini`、`bf1bot_spot.ini`、`_FUCK_EA_App.reg` 文件，支持 `一键隔离` 至 `_bf1_legacy_stash/` 并支持恢复。官方文件 `preloader_l.dll` 不参与扫描和隔离，支持恢复旧客户端曾隔离的同名文件，恢复时禁止覆盖现有文件。
- **对称双模式卡片**：
  - `离线人机模式 (v0.4)`：将 `payload_v04/` 内的 7 个文件部署到《战地 1》根目录。对 `2.63 GB` 的 `navigation.bf1pack` 优先采用**同盘符 `os.replace` 秒级移动**（跨盘符时走流式拷贝并提示进度），并保留用户已有的 `config.txt` 和 `BF1Offline.db`。
  - `正版在线模式`：将游戏根目录下的 `bf1_no_drm.exe`、`dinput8.dll`、`2042LSX.dll`、`navigation.bf1pack` 等 v0.4 文件安全移回客户端暂存仓，恢复正版纯净目录状态（零残留），完整保留个人存档备份。

### 4.4 Page 4：联机服务器列表 / `_JoinServer.bat` 管理页（`page-servers`）

1:1 复用原第 4 页顶部工具栏 + 提示卡 + 主体列表区框架：
- **顶部工具栏**：标题 `联机服务器` + 计数胶囊（`共 N 个服务器`），按钮组：`导入 .bat`、`导出 .bat`、`新增服务器`、`一键连接`。
- **提示说明卡**：说明 `-Client.ServerIp <IP>:<Port>` 启动原理、默认联机端口 `25200` 放行提示、以及选中服务器后如何联动概览页的直连开关与覆盖生成游戏目录 `_JoinServer.bat`。
- **预置服务器清单**（存储在 `data/servers.json`）：
  - 默认内置示例：
    1. `v0.4 示例服务器` (`172.19.163.2:25200`) — 来自原始 `_JoinServer.bat`
    2. `本机回环测试服` (`127.0.0.1:25200`) — 单机开服调试模板
    3. `局域网联机模板` (`192.168.1.100:25200`) — 局域网/组网联机示例
    4. `社区服模板 A` (`127.0.0.1:25201`) — 预留扩展条目
- **交互功能**：
  - 支持新增、编辑、删除服务器条目（名称、IP、端口、模式标签、备注）。
  - 选中某条服务器后，可点击「设为默认」同步写入游戏根目录 `_JoinServer.bat` 并联动概览页直连模式；支持 TCP 端口延迟测试（异步探测可达性提示）；支持选择外部 `.bat` 导入提取 `-Client.ServerIp` 参数，或将条目导出为标准 `.bat` 脚本。

### 4.5 Page 5：版本与关于页（`page-about`）

- **左侧文档树**：搜索框 + `关于项目`（署名 `NKBaa`，致敬 `Misaka_Mikoto_01` 与 `icarusky`）+ 版本树（自动解析 `data/v04_notes.txt` 展示 `v0.4`、`v0.3`、`v0.2` 以及客户端自身发布版本）。
- **右侧阅读与更新区**：
  - 默认拉取 `https://raw.githubusercontent.com/NKBaa/BF1-BOT/main/update_manifest.json`（内置国内加速镜像与直连回退）。
  - 支持 `检查更新`、`立即更新`、`本地补丁`（导入增量 `.zip`）与 `回滚`（从 `backups/update_backup_*` 恢复）。

---

## 5. 目录结构规范

```text
BF1-BOT/
├── main.py                      # 入口：本地 HTTP 服务 + PyWebView 无框窗口宿主
├── version.json                 # 客户端版本与更新源配置 (NKBaa/BF1-BOT)
├── CHANGELOG.md                 # 客户端发布日志
├── README.md                    # 仓库说明文档
├── backend/
│   ├── __init__.py
│   ├── config_manager.py        # config.txt / user.cfg 保注释读写与预设应用
│   ├── mode_manager.py          # 游戏目录探测、旧版隔离、在线/离线秒级切换、存档管理
│   ├── plugin_downloader.py     # NKBaa/BF1-BOT-Plugins 分卷下载、SHA-256 校验合并与本地zip导入
│   ├── server_manager.py        # 服务器列表 CRUD、_JoinServer.bat 导入导出与生成
│   ├── process_manager.py       # bf1_no_drm.exe 离线/联机启动、EAGameLocale 注入与监控
│   └── updater.py               # GitHub update_manifest.json 增量热更新与一键回滚
├── webui/
│   ├── index.html               # 1:1 复刻 WinUI 3 五页结构
│   ├── style.css                # 1:1 复刻 Dark Mica 样式
│   ├── app.js                   # 前端状态机与 REST API 联调
│   ├── bg_bf1.jpg               # 全屏壁纸（已就位）
│   └── app.ico                  # 应用图标（已就位）
├── data/
│   ├── v04_notes.txt            # 提取自插件 _说明.txt（已就位）
│   ├── plugin_manifest.json     # 7 文件及分卷校验基线
│   ├── servers.json             # 默认联机服务器清单模板
│   └── presets.json             # 5 档战场规模预设配置
├── installer/
│   ├── build_client.ps1         # PyInstaller 打包脚本
│   └── bf1_bot_setup.iss        # Inno Setup 6 单文件安装包脚本
└── payload_v04/                 # 运行时下载或导入后存放 v0.4 插件（不打入源码仓库与安装包）
```

---

## 6. REST API 接口契约

所有接口均由本地 `ThreadingHTTPServer`（`127.0.0.1:<随机端口>`）提供，统一返回 JSON：`{"ok": bool, "msg": str, "data": ...}`。

- **状态与窗口**：`GET /api/status`、`GET /api/ui/bg`、`POST /api/ui/pick-bg`、`POST /api/ui/reset-bg`
- **概览与启动**：`POST /api/preset/apply`、`POST /api/launch/start`、`POST /api/launch/stop`、`POST /api/player/save`
- `POST /api/config/save` 可附带 `launch_mode`（`offline` 或 `official`），`GET /api/config/read` 返回持久化启动方式。`POST /api/launch/start` 接受 `launch_mode`，服务器直连继续使用 `connected=true`。
- **控制台与存档**：`GET /api/config/read`、`POST /api/config/save`、`POST /api/config/recommended`、`POST /api/config/open-file`、`POST /api/db/backup`、`POST /api/db/restore`、`POST /api/db/reset`、`POST /api/cache/clear-license`
- **模式切换与插件下载**：`POST /api/mode/pick-dir`、`POST /api/mode/set-dir`、`POST /api/mode/deploy-offline`、`POST /api/mode/switch-online`、`POST /api/mode/stash-legacy`、`POST /api/mode/restore-legacy`、`GET /api/plugin/download-status`、`POST /api/plugin/start-download`、`POST /api/plugin/cancel-download`、`POST /api/plugin/import-zip`
- **联机服务器管理**：`GET /api/servers/list`、`POST /api/servers/save`、`POST /api/servers/delete`、`POST /api/servers/set-active`、`POST /api/servers/import-bat`、`POST /api/servers/export-bat`、`POST /api/servers/ping`
- **文档与热更新**：`GET /api/changelog`、`GET /api/updater/status`、`POST /api/updater/check`、`POST /api/updater/apply-remote`、`POST /api/updater/apply-local`、`POST /api/updater/rollback`

---

## 7. 构建、验收与实机测试清单

1. **构建客户端与安装包**：
   - 运行 `pyinstaller` 生成独立目录 `dist/BF1-BOT/`。
   - 使用 `C:\Program Files (x86)\Inno Setup 6\ISCC.exe` 编译 `installer/bf1_bot_setup.iss`，产出单文件 `BF1-BOT-Setup-v1.0.0.exe`。
2. **功能验收项**：
   - 安装与卸载验证：安装至独立目录并创建桌面快捷方式；卸载不删除游戏目录与 `BF1Offline.db`。
   - 插件下载与校验：验证应用内拉取 `NKBaa/BF1-BOT-Plugins` 分卷、合并及 SHA-256 校验，以及本地导入 `BF1BOT_5161504_Alpha_v0.4.zip`。
   - 模式切换验证：同盘符切换 `v0.4 离线模式` ⇄ `正版在线模式` 耗时 < 2 秒且在线态游戏根目录无任何注入文件残留。
   - 游戏本体联调（待《战地 1》重装完毕后执行）：实测 `bf1_no_drm.exe` 离线启动、`EAGameLocale` 切换生效、`user.cfg` 参数生效以及 `-Client.ServerIp` 直连启动参数。
