from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import wintypes

from .mode_manager import MANAGED


class ProcessManager:
    def __init__(self, mode, settings, servers, log):
        self.mode, self.settings, self.servers, self.log = mode, settings, servers, log
        self.process = None

    def status(self):
        if self.process and self.process.poll() is None:
            return {"running": True, "pid": self.process.pid, "can_stop": True}
        if self.process:
            self.log(f"游戏进程已退出，返回码 {self.process.returncode}")
            self.process = None
        running, result = self.mode.running()
        return {"running": running, "pid": result[0][0] if result else None, "can_stop": False}

    def launch(self, connected=False, launch_mode="offline"):
        if launch_mode not in ("offline", "official"):
            raise ValueError("不支持的启动方式")
        if self.status()["running"]:
            raise ValueError("游戏已经运行")
        game = self.mode.game_dir()
        if launch_mode == "official":
            if not (game / "bf1.exe").is_file():
                raise ValueError("未找到官方 bf1.exe，请等待游戏下载完成或重新选择游戏目录")
            if self.mode.journal.exists() or self.mode.legacy_files() or any((game / name).exists() for name in MANAGED[:4]):
                raise ValueError("请先在模式切换页切换为正版在线模式并处理旧版残留")
            # Steam owns authentication for installations in a Steam library.
            manifest = game.parent.parent / "appmanifest_1238840.acf"
            if manifest.is_file():
                try:
                    os.startfile("steam://rungameid/1238840")
                except OSError:
                    self.process = subprocess.Popen([str(game / "bf1.exe")], cwd=game, shell=False)
            else:
                self.process = subprocess.Popen([str(game / "bf1.exe")], cwd=game, shell=False)
            self.log("已请求官方启动，请在 Steam / EA app 中完成登录")
            return self.status()
        verified, missing = self.mode.downloader.verified_payload()
        if not verified:
            raise ValueError("插件文件校验未通过，请重新导入或下载：" + ", ".join(missing))
        if not all((game / name).is_file() for name in ("bf1_no_drm.exe", "dinput8.dll", "2042LSX.dll", "navigation.bf1pack")):
            raise ValueError("请先部署 v0.4 离线人机插件")
        args = [str(game / "bf1_no_drm.exe")]
        if connected:
            server = self.servers.active()
            if not server:
                raise ValueError("请先选择联机服务器")
            args.extend(["-Client.ServerIp", self.servers.address(server)])
        environment = {**os.environ, "EAGameLocale": self.settings.get("locale", "zh_TW")}
        self.process = subprocess.Popen(args, cwd=game, env=environment, shell=False)
        self.log(f"已启动游戏 · PID {self.process.pid}" + (f" · {args[-1]}" if connected else ""))
        return self.status()

    def stop(self):
        if not self.process or self.process.poll() is not None:
            raise ValueError("当前没有由客户端启动的游戏")
        if os.name != "nt":
            self.process.terminate()
            return
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        callback_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        user32.EnumWindows.argtypes = [callback_type, wintypes.LPARAM]
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.IsWindowVisible.argtypes = [wintypes.HWND]
        sent = False

        @callback_type
        def close_window(hwnd, _):
            nonlocal sent
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            if pid.value == self.process.pid and user32.IsWindowVisible(hwnd):
                sent = bool(user32.PostMessageW(hwnd, 0x0010, 0, 0)) or sent
            return True

        user32.EnumWindows(close_window, 0)
        if not sent:
            raise ValueError("游戏窗口尚未就绪，请稍候或在游戏内退出")
        self.log("已向游戏窗口发送关闭请求")
