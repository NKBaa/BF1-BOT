from __future__ import annotations

import argparse
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import webbrowser
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse
import json

from backend.common import FileTransaction, Jobs, Settings, atomic_bytes, decode_text
from backend.config_manager import ConfigManager
from backend.mode_manager import ModeManager
from backend.plugin_downloader import PluginDownloader
from backend.process_manager import ProcessManager
from backend.server_manager import ServerManager
from backend.storage import GameStorage
from backend.updater import Updater

ASSETS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
STATIC = {"/": "webui/index.html", "/index.html": "webui/index.html", "/style.css": "webui/style.css",
          "/app.js": "webui/app.js", "/app.ico": "webui/app.ico", "/bg_bf1.jpg": "webui/bg_bf1.jpg"}


class Service:
    def __init__(self, root, assets=ASSETS):
        self.root, self.assets = Path(root).resolve(), Path(assets)
        self.root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.log_lock = threading.Lock()
        self.logs = deque(maxlen=100)
        self.window = None
        self.token = secrets.token_urlsafe(32)
        self.settings = Settings(self.root)
        (self.root / "data").mkdir(exist_ok=True)
        for name in ("plugin_manifest.json",):
            target = self.root / "data" / name
            if not target.exists():
                shutil.copyfile(self.assets / "data" / name, target)
        self.jobs = Jobs(self.lock, self.log)
        self.mode = ModeManager(self.root, self.settings, self.lock, self.log)
        self.config = ConfigManager(self.settings, self.mode)
        self.plugins = PluginDownloader(self.root, self.jobs, self.log)
        self.mode.downloader = self.plugins
        self.plugins.game_dir = lambda: self.mode.game_dir(optional=True)
        self.servers = ServerManager(self.root, self.assets, self.settings, self.mode)
        self.process = ProcessManager(self.mode, self.settings, self.servers, self.log)
        self.storage = GameStorage(self.root, self.mode)
        self.updater = Updater(self.root, self.assets, self.jobs)
        for journal in (self.mode.journal, self.updater.journal, self.storage.directory / "restore_transaction.json"):
            FileTransaction.recover(journal)
        if not self.mode.game_dir(optional=True):
            self.mode.detect()
        self.log("BF1-BOT 已就绪")

    def log(self, message):
        with self.log_lock:
            self.logs.append(dict(time=datetime.now().strftime("%H:%M:%S"), text=str(message)))

    def status(self):
        with self.log_lock:
            logs = list(self.logs)
        active = self.servers.active()
        return {**self.mode.status(self.plugins), **self.process.status(), "job": self.jobs.snapshot(),
                "server": {**active, "address": self.servers.address(active)} if active else None,
                "preset": self.settings.get("preset", 2), "version": self.updater.current()["version"], "logs": logs}

    def config_status(self):
        return {**self.config.read(), "storage": self.storage.status(),
                "launch_mode": self.settings.get("launch_mode", "offline"),
                "game_dir": bool(self.mode.game_dir(optional=True))}

    def chooser(self, kind, filters=(), filename=""):
        if not self.window:
            raise ValueError("文件选择器仅在桌面窗口中可用")
        import webview
        result = self.window.create_file_dialog(getattr(webview.FileDialog, kind), save_filename=filename,
                                                file_types=filters)
        return str(result[0]) if result else None

    def selected(self, payload, kind, files=(), filename=""):
        return payload.get("path") or self.chooser(kind, files, filename)

    def wallpaper(self):
        suffix = self.settings.get("wallpaper", "")
        path = self.root / "data" / ("wallpaper" + suffix)
        return path if suffix in (".jpg", ".png", ".webp") and path.is_file() else self.updater.asset("webui/bg_bf1.jpg")

    def set_wallpaper(self, payload):
        from PIL import Image, ImageOps
        from io import BytesIO
        source = self.selected(payload, "OPEN", ("图片 (*.jpg;*.jpeg;*.png;*.webp)",))
        if not source:
            return {"cancelled": True}
        if Path(source).stat().st_size > 50 * 1024 * 1024:
            raise ValueError("壁纸文件需小于 50 MB")
        with Image.open(source) as image:
            image = ImageOps.exif_transpose(image).convert("RGB")
            image.thumbnail((3840, 2160))
            output = BytesIO()
            image.save(output, format="JPEG", quality=91)
        atomic_bytes(self.root / "data/wallpaper.jpg", output.getvalue())
        self.settings.set(wallpaper=".jpg")
        return {}

    def reset_wallpaper(self):
        self.settings.set(wallpaper="")
        (self.root / "data/wallpaper.jpg").unlink(missing_ok=True)

    def changelog(self):
        notes = decode_text(self.updater.asset("data/v04_notes.txt").read_bytes())[0]
        plugin_text, _, instructions = notes.partition("使用方法：")
        sections = re.split(r"(?m)^\s*(v\d+\.\d+)\s*[：:]\s*", plugin_text)
        entries = [dict(id="plugin-" + ver, title=f"插件 {ver}", author="Misaka_Mikoto_01", body=body.strip())
                   for ver, body in zip(sections[1::2], sections[2::2])]
        client = self.updater.current()
        entries.insert(0, dict(id="client", title=f"客户端 v{client['version']}", author=client["author"],
                               date=client["released_at"], body=self.updater.asset("CHANGELOG.md").read_text(encoding="utf-8")))
        return {"entries": entries, "guide": instructions.strip(), "credits": ["NKBaa", "Misaka_Mikoto_01", "icarusky"]}

    def set_dir(self, path):
        if self.process.status()["running"]:
            raise ValueError("游戏运行中，请退出后再切换目录")
        result = self.mode.set_dir(path)
        draft = self.root / "data/config.txt"
        config = Path(result) / "config.txt"
        if draft.is_file() and not config.exists():
            atomic_bytes(config, draft.read_bytes())
        self.log("已选择游戏目录 · " + result)
        return self.status()

    def open_config(self):
        path = self.config.path()
        if not path.exists():
            from backend.config_manager import DEFAULT_CONFIG
            atomic_bytes(path, DEFAULT_CONFIG.encode("utf-8"))
        subprocess.Popen(["notepad.exe", str(path)])

    def launch(self, payload):
        # Explicit server connections retain the existing private-server API.
        launch_mode = payload.get("launch_mode", "offline" if "connected" in payload else self.settings.get("launch_mode", "offline"))
        return self.process.launch(bool(payload.get("connected", self.settings.get("connect_direct", False))), launch_mode)

    def save_config(self, payload):
        values = dict(payload)
        launch_mode = values.pop("launch_mode", None)
        if launch_mode is not None and launch_mode not in ("offline", "official"):
            raise ValueError("不支持的启动方式")
        self.config.save(values)
        if launch_mode is not None:
            self.settings.set(launch_mode=launch_mode)
        return self.config_status()

    def save_player(self, payload):
        fields = {key: payload[key] for key in ("Name", "UnlockAll") if key in payload}
        result = self.config.save(fields)
        if "connected" in payload:
            self.settings.set(connect_direct=bool(payload["connected"]))
        return result

    def mode_task(self, name, method):
        if self.process.status()["running"]:
            raise ValueError("游戏运行中，无法切换目录文件")
        return self.jobs.start(name, method)

    def chosen_call(self, payload, method, filter_type, kind="OPEN", filename=""):
        choice = self.selected(payload, kind, (filter_type,), filename)
        return method(choice) if choice else {"cancelled": True}

    def deploy(self, job):
        self.mode.deploy(job)
        active = self.servers.active()
        if active and self.settings.get("active_server"):
            self.servers.sync_script(active, deployed_only=True)

    def dispatch(self, verb, path, body):
        get = {
            "/api/status": self.status, "/api/config/read": self.config_status,
            "/api/plugin/download-status": self.plugins.status, "/api/servers/list": self.servers.list,
            "/api/changelog": self.changelog, "/api/updater/status": self.updater.status,
            "/api/presets": lambda: json.loads((self.assets / "data/presets.json").read_text(encoding="utf-8")),
        }
        post = {
            "/api/ui/pick-bg": lambda: self.set_wallpaper(body), "/api/ui/reset-bg": self.reset_wallpaper,
            "/api/preset/apply": lambda: self.config.preset(body["index"]),
            "/api/launch/start": lambda: self.launch(body), "/api/launch/stop": self.process.stop,
            "/api/player/save": lambda: self.save_player(body),
            "/api/config/save": lambda: self.save_config(body), "/api/config/recommended": self.config.recommended,
            "/api/config/open-file": self.open_config,
            "/api/mode/open-dir": lambda: os.startfile(self.mode.game_dir()),
            "/api/db/backup": self.storage.backup, "/api/db/restore": lambda: self.storage.replace(body["backup"]),
            "/api/db/reset": self.storage.replace, "/api/cache/clear-license": self.storage.clear_license,
            "/api/mode/pick-dir": lambda: ((choice := self.chooser("FOLDER")) and self.set_dir(choice)) or {"cancelled": True},
            "/api/mode/set-dir": lambda: self.set_dir(body["path"]),
            "/api/mode/deploy-offline": lambda: self.mode_task("正在部署离线模式", self.deploy),
            "/api/mode/switch-online": lambda: self.mode_task("正在切换正版在线模式", self.mode.switch_online),
            "/api/mode/stash-legacy": lambda: self.mode_task("正在隔离旧版文件", self.mode.stash),
            "/api/mode/restore-legacy": lambda: self.mode_task("正在恢复旧版文件", self.mode.restore_stash),
            "/api/plugin/start-download": self.plugins.start,
            "/api/plugin/cancel-download": self.jobs.cancel.set,
            "/api/plugin/import-zip": lambda: self.chosen_call(body, self.plugins.import_zip, "插件压缩包 (*.zip)"),
            "/api/servers/save": lambda: self.servers.save(body),
            "/api/servers/delete": lambda: self.servers.delete(body["id"]),
            "/api/servers/set-active": lambda: self.servers.set_active(body["id"]),
            "/api/servers/import-bat": lambda: self.chosen_call(body, self.servers.import_bat, "批处理 (*.bat)"),
            "/api/servers/export-bat": lambda: self.chosen_call(body, lambda path: atomic_bytes(path, self.servers.script(self.servers.find(body["id"]))),
                                                                "批处理 (*.bat)", "SAVE", "_JoinServer.bat"),
            "/api/servers/ping": lambda: self.servers.ping(body["id"]),
            "/api/updater/check": self.updater.check, "/api/updater/apply-remote": self.updater.apply_remote,
            "/api/updater/apply-local": lambda: self.chosen_call(body, self.updater.apply_local, "客户端增量补丁 (*.zip)"),
            "/api/updater/rollback": self.updater.rollback,
        }
        action = (get if verb == "GET" else post).get(path)
        if action is None:
            raise LookupError("接口不存在")
        independent = {"/api/plugin/cancel-download", "/api/servers/ping", "/api/updater/check"}
        if verb == "GET" or path in independent:
            return action()
        if self.jobs.snapshot()["running"]:
            raise RuntimeError("请等待当前任务完成")
        with self.lock:
            if self.jobs.snapshot()["running"]:
                raise RuntimeError("请等待当前任务完成")
            return action()


class ApiHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_data(self, code, payload, mime):
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
        try:
            self.end_headers()
            self.wfile.write(payload)
        except (ConnectionError, BrokenPipeError):
            pass

    def answer(self, code, ok, message, data=None):
        self.send_data(code, json.dumps(dict(ok=ok, msg=message, data=data), ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")

    def check_host(self):
        return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

    def do_GET(self):
        if not self.check_host():
            return self.answer(403, False, "请求来源无效")
        path = urlparse(self.path).path
        service = self.server.service
        if path in STATIC or path == "/api/ui/bg":
            file = service.wallpaper() if path == "/api/ui/bg" else service.updater.asset(STATIC[path])
            try:
                data = file.read_bytes()
                if path in ("/", "/index.html"):
                    meta = f'<meta name="bf1-token" content="{service.token}">'.encode()
                    data = data.replace(b"<head>", b"<head>" + meta, 1)
                mime = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
                if file.suffix in (".html", ".js", ".css"):
                    mime += "; charset=utf-8"
                return self.send_data(200, data, mime)
            except OSError:
                return self.answer(404, False, "资源不存在")
        self.handle_api("GET", path)

    def do_POST(self):
        if not self.check_host() or self.headers.get("Origin") not in (None, f"http://127.0.0.1:{self.server.server_port}"):
            return self.answer(403, False, "请求来源无效")
        if not secrets.compare_digest(self.headers.get("X-BF1-Token", ""), self.server.service.token):
            return self.answer(403, False, "会话已失效，请重新打开客户端")
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 65536 or self.headers.get_content_type() != "application/json":
                raise ValueError("无效的请求内容")
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError("请求正文必须为 JSON 对象")
        except (ValueError, UnicodeError) as exc:
            return self.answer(400, False, str(exc))
        self.handle_api("POST", urlparse(self.path).path, body)

    def handle_api(self, verb, path, body=None):
        service = self.server.service
        try:
            result = service.dispatch(verb, path, body or {})
            message = "操作成功"
            if verb == "POST" and path not in ("/api/servers/ping", "/api/config/save") and not (
                isinstance(result, dict) and result.get("cancelled")
            ):
                service.log(POST_MESSAGES.get(path, message))
            self.answer(200, True, POST_MESSAGES.get(path, message), result)
        except (ValueError, KeyError, TypeError) as exc:
            service.log(str(exc))
            self.answer(400, False, str(exc))
        except LookupError as exc:
            self.answer(404, False, str(exc))
        except Exception as exc:
            service.log(str(exc))
            self.answer(409, False, str(exc))


POST_MESSAGES = {
    "/api/preset/apply": "已应用战场规模预设", "/api/player/save": "已保存玩家配置",
    "/api/config/recommended": "已恢复推荐设置", "/api/db/backup": "已备份进度", "/api/db/restore": "已还原进度",
    "/api/db/reset": "已重置进度并备份原存档", "/api/cache/clear-license": "已清理授权缓存",
    "/api/mode/deploy-offline": "已开始部署离线模式", "/api/mode/switch-online": "已开始切换正版在线模式",
    "/api/plugin/start-download": "已开始下载插件", "/api/plugin/cancel-download": "已请求取消",
    "/api/plugin/import-zip": "已开始导入插件", "/api/servers/set-active": "已设为默认服务器",
}


class WindowApi:
    def __init__(self, service):
        self._service = service
        self._maximized = False

    def win_minimize(self):
        self._service.window.minimize()

    def win_toggle_max(self):
        window = self._service.window
        if self._maximized:
            window.restore()
        else:
            window.maximize()
        return self._maximized

    def win_close(self):
        self._service.window.destroy()

    def open_external(self, url):
        parsed = urlparse(url)
        if parsed.scheme == "https" and parsed.netloc == "github.com":
            webbrowser.open(url)


def create_server(service, port=0):
    server = ThreadingHTTPServer(("127.0.0.1", port), ApiHandler)
    server.service = service
    return server


def main():
    parser = argparse.ArgumentParser(description="BF1-BOT desktop client")
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--headless", action="store_true", help="Expose the local Web UI for development")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    runtime = args.data_dir or (Path(sys.executable).parent if getattr(sys, "frozen", False)
                                else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BF1-BOT-Dev")
    if not args.data_dir and not os.access(runtime if runtime.exists() else runtime.parent, os.W_OK):
        runtime = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "BF1-BOT"
    service = Service(runtime)
    with create_server(service, args.port) as server:
        url = f"http://127.0.0.1:{server.server_port}/"
        if args.headless:
            print(url, flush=True)
            server.serve_forever()
            return
        import webview
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        api = WindowApi(service)
        service.window = window = webview.create_window("BF1-BOT", url, js_api=api, width=1080, height=740,
                                                         min_size=(940, 640), frameless=True, easy_drag=False,
                                                         background_color="#1C1C1C")

        def set_maximized():
            api._maximized = True

        def set_restored():
            api._maximized = False

        window.events.maximized += set_maximized
        window.events.restored += set_restored
        webview.start(gui="edgechromium", icon=str(ASSETS / "webui/app.ico"))
        server.shutdown()


if __name__ == "__main__":
    main()
