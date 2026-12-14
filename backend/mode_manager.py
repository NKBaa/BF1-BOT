from __future__ import annotations

import os
import re
import shutil
import time
import hashlib
from pathlib import Path

from .common import FileTransaction, read_json, sha256

MANAGED = ("bf1_no_drm.exe", "dinput8.dll", "2042LSX.dll", "navigation.bf1pack", "_JoinServer.bat", "_说明.txt")
LEGACY = ("BF1OFFLINE.exe", "bf1bot.dll", "bf1bot_tweaks.ini", "bf1bot_spot.ini",
          "_FUCK_EA_App.reg")
# preloader_l.dll is shipped by EA. Older clients may have quarantined it.
RESTORABLE_LEGACY = (*LEGACY, "preloader_l.dll")


class ModeManager:
    def __init__(self, root, settings, mutation_lock, log):
        self.root, self.settings = Path(root), settings
        self.client_data = self.root / "data"
        self.plugin = self.root / "payload_v04"
        self.lock, self.log = mutation_lock, log
        self.journal = self.client_data / "mode_transaction.json"
        self.downloader = None

    def game_dir(self, optional=False):
        value = self.settings.get("game_dir", "")
        if value and Path(value).is_dir():
            return Path(value)
        if optional:
            return None
        raise ValueError("请先选择《战地 1》游戏目录")

    def config_path(self):
        game = self.game_dir(optional=True)
        return game / "config.txt" if game else self.root / "data/config.txt"

    def detect(self):
        roots = [Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)")),
                 Path(os.environ.get("ProgramFiles", "C:/Program Files")),
                 Path(os.environ.get("ProgramW6432", "C:/Program Files")),
                 Path(os.environ.get("LOCALAPPDATA", "C:/Users")) / "Steam"]
        candidates = []
        if os.name == "nt":
            import winreg
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                for key_name in (r"SOFTWARE\EA Games\Battlefield 1", r"SOFTWARE\WOW6432Node\EA Games\Battlefield 1",
                                 r"SOFTWARE\Origin Games\Battlefield 1", r"SOFTWARE\Valve\Steam"):
                    try:
                        with winreg.OpenKey(hive, key_name) as key:
                            for field in ("Install Dir", "InstallDir", "InstallPath", "SteamPath"):
                                try:
                                    path = Path(winreg.QueryValueEx(key, field)[0])
                                    if "Steam" in key_name:
                                        roots.append(path.parent)
                                    elif (path / "bf1.exe").is_file() or (path / "bf1_no_drm.exe").is_file():
                                        candidates.append(path)
                                except OSError:
                                    pass
                    except OSError:
                        pass
        for root in roots:
            libraries = root / "Steam/steamapps/libraryfolders.vdf"
            if libraries.is_file():
                for library in re.findall(r'"path"\s+"([^"]+)"', libraries.read_text(encoding="utf-8", errors="replace")):
                    path = Path(library.replace("\\\\", "\\")) / "steamapps/common/Battlefield 1"
                    if (path / "bf1.exe").is_file() or (path / "bf1_no_drm.exe").is_file():
                        candidates.append(path.resolve())
            for candidate in (root / "Steam/steamapps/common/Battlefield 1",
                              root / "SteamLibrary/steamapps/common/Battlefield 1",
                              root / "EA Games/Battlefield 1", root / "Origin Games/Battlefield 1"):
                if (candidate / "bf1.exe").is_file() or (candidate / "bf1_no_drm.exe").is_file():
                    candidates.append(candidate.resolve())
        if candidates and not self.settings.get("game_dir"):
            self.settings.set(game_dir=str(candidates[0]))
        return candidates

    def set_dir(self, value):
        path = Path(value).expanduser().resolve()
        if path == self.plugin or path == self.root or self.plugin in path.parents:
            raise ValueError("请选择独立的游戏安装目录")
        if not path.is_dir() or not ((path / "bf1.exe").is_file() or
                                     (path / "bf1_no_drm.exe").is_file() or
                                     (path / "config.txt").is_file()):
            raise ValueError("此目录没有检测到《战地 1》文件")
        self.settings.set(game_dir=str(path))
        return str(path)

    def status(self, downloader):
        game = self.game_dir(optional=True)
        offline_files = [name for name in MANAGED[:4] if game and (game / name).exists()]
        legacy = self.legacy_files()
        stash = bool(game and (game / "_bf1_legacy_stash").exists())
        verified, plugin_missing = downloader.verified_payload()
        if game is None:
            health = "未选择游戏目录"
        elif self.journal.exists():
            health = "等待事务恢复"
        elif legacy:
            health = "存在旧版残留"
        elif offline_files:
            health = "v0.4 已就绪" if verified and all((game / n).is_file() for n in MANAGED[:4]) else "存在旧版残留"
        elif (game / "bf1.exe").is_file():
            health = "在线纯净态"
        else:
            health = "插件未下载"
        return dict(game_dir=str(game) if game else "", health=health, plugin_ready=verified,
                    missing_files=plugin_missing, legacy=legacy, stash_available=stash,
                    offline_active=bool(game and verified and all((game / n).is_file() for n in MANAGED[:4])),
                    online_active=bool(game and not offline_files and not legacy),
                    client_version="1.0.2", attribution="NKBaa · 向 Misaka_Mikoto_01 与 icarusky 致敬",
                    launch_connected=self.settings.get("connect_direct", False),
                    launch_mode=self.settings.get("launch_mode", "offline"),
                    active_server=self.settings.get("active_server", ""))

    def deploy(self, job):
        game = self.game_dir()
        verified, missing = self.downloader.verified_payload()
        if not verified:
            raise ValueError("插件文件不完整或校验失败：" + ", ".join(missing))
        running, _ = self.running()
        if running:
            raise ValueError("游戏运行中，无法切换目录文件")
        if self.legacy_files():
            raise ValueError("请先隔离旧版残留文件")
        source, target = self.plugin, game
        conflict = [n for n in MANAGED[:4] if (target / n).exists() and (source / n).exists()]
        if conflict:
            same = [n for n in conflict if (target / n).stat().st_size == (source / n).stat().st_size
                    and sha256(target / n) == sha256(source / n)]
            conflict = list(set(conflict) - set(same))
            if conflict:
                raise ValueError("游戏目录已有不同版本文件，请切换在线模式或先备份：" + ", ".join(conflict))
        with FileTransaction(self.journal, job.report) as tx:
            for name in MANAGED:
                origin, destination = source / name, target / name
                if destination.exists() and origin.exists() and name in MANAGED[:4]:
                    continue
                if origin.exists() and destination.exists():
                    continue
                if origin.exists():
                    tx.move(origin, destination)
                elif name == "_JoinServer.bat" and destination.exists():
                    pass
                elif name in MANAGED[:4]:
                    raise ValueError(f"插件或游戏目录缺少文件 {name}")
            if not (game / "config.txt").exists():
                tx.copy(self.plugin / "config.txt", game / "config.txt")

    def switch_online(self, job):
        game = self.game_dir()
        running, _ = self.running()
        if running:
            raise ValueError("游戏运行中，无法切换目录文件")
        self.plugin.mkdir(parents=True, exist_ok=True)
        duplicates = self.client_data / ".mode_duplicates"
        if duplicates.exists():
            shutil.rmtree(duplicates)
        with FileTransaction(self.journal, job.report) as tx:
            for name in MANAGED:
                source = game / name
                if not source.exists():
                    continue
                target = self.plugin / name
                if target.exists():
                    if name == "_JoinServer.bat":
                        tx.move(target, duplicates / name)
                        tx.move(source, target)
                        continue
                    if target.stat().st_size != source.stat().st_size or sha256(target) != sha256(source):
                        raise ValueError(f"插件暂存区已有不同文件 {name}，请先备份暂存文件")
                    tx.move(source, duplicates / name)
                    continue
                tx.move(source, target)
        if duplicates.exists():
            shutil.rmtree(duplicates)

    def legacy_files(self):
        game = self.game_dir(optional=True)
        return [name for name in LEGACY if game and (game / name).is_file()]

    def stash(self, job):
        game = self.game_dir()
        running, _ = self.running()
        if running:
            raise ValueError("游戏运行中，无法隔离文件")
        stash = game / "_bf1_legacy_stash"
        names = self.legacy_files()
        with FileTransaction(self.journal, job.report) as tx:
            for name in names:
                target = stash / f"{time.strftime('%Y%m%d_%H%M%S')}_{name}"
                tx.move(game / name, target)

    def restore_stash(self, job):
        game = self.game_dir()
        stash = game / "_bf1_legacy_stash"
        if not stash.exists():
            raise ValueError("没有可恢复的隔离文件")
        running, _ = self.running()
        if running:
            raise ValueError("游戏运行中，无法恢复文件")
        with FileTransaction(self.journal, job.report) as tx:
            for path in sorted(stash.iterdir()):
                match = next((name for name in RESTORABLE_LEGACY if path.name.endswith("_" + name)), None)
                if not match:
                    continue
                if (game / match).exists():
                    raise ValueError(f"游戏目录已有文件，未覆盖 {match}")
                tx.move(path, game / match)

    def running(self):
        names = {"bf1.exe", "bf1_no_drm.exe"}
        result = []
        try:
            for proc in os.scandir("/proc"):
                if proc.name.isdecimal():
                    try:
                        name = Path(proc.path, "comm").read_text().strip().lower()
                        if name in names:
                            result.append((int(proc.name), name))
                    except OSError:
                        pass
        except OSError:
            pass
        if os.name == "nt":
            import subprocess
            try:
                proc = subprocess.run(["tasklist", "/FO", "CSV", "/NH"], capture_output=True,
                                      text=True, timeout=5, creationflags=0x08000000)
                result = [(0, match.group(1).lower()) for match in
                          re.finditer(r'"(bf1(?:_no_drm)?\.exe)"', proc.stdout, re.I)]
            except Exception:
                result = []
        return bool(result), result

    def game_config_open(self):
        return self.config_path()
