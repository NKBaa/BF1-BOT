from __future__ import annotations

import ipaddress
import re
import socket
import time
from pathlib import Path
from uuid import uuid4

from .common import atomic_bytes, decode_text, read_json, write_json
from .config_manager import integer


class ServerManager:
    def __init__(self, root, assets, settings, mode):
        self.path = Path(root) / "data/servers.json"
        self.default = read_json(Path(assets) / "data/servers.json", [])
        self.settings, self.mode = settings, mode

    def list(self):
        servers = read_json(self.path, self.default)
        active = self.settings.get("active_server", servers[0]["id"] if servers else "")
        return {"items": servers, "active": active}

    def find(self, server_id):
        server = next((item for item in self.list()["items"] if item["id"] == server_id), None)
        if not server:
            raise ValueError("服务器条目不存在")
        return server

    def active(self):
        server_id = self.list()["active"]
        return self.find(server_id) if server_id else None

    @staticmethod
    def address(server):
        host = server["host"]
        return f"{'[' + host + ']' if ':' in host else host}:{server['port']}"

    @staticmethod
    def script(server):
        return (f'@echo off\r\n"%~dp0bf1_no_drm.exe" -Client.ServerIp {ServerManager.address(server)}\r\n').encode("ascii")

    def save(self, data):
        server_id = data.get("id") or uuid4().hex
        name = str(data.get("name", "")).strip()
        if not name or len(name) > 80:
            raise ValueError("服务器名称需为 1–80 个字符")
        host = str(data.get("host", "")).strip().strip("[]")
        try:
            host = str(ipaddress.ip_address(host))
        except ValueError:
            if not re.fullmatch(r"(?=.{1,253}\Z)[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", host) or any(
                not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
                for part in host.split(".")
            ):
                raise ValueError("请填写有效的 IP 地址或主机名") from None
        if "%" in host:
            raise ValueError("IP 地址不支持区域标识符")
        server = dict(id=server_id, name=name, host=host, port=integer(data.get("port", 25200), 1, 65535),
                      mode=str(data.get("mode", "")).strip()[:60], note=str(data.get("note", "")).strip()[:300])
        listing = self.list()
        servers = listing["items"]
        replaced = False
        for index, old in enumerate(servers):
            if old["id"] == server_id:
                servers[index], replaced = server, True
                break
        if not replaced:
            servers.append(server)
        write_json(self.path, servers)
        if server_id == listing["active"]:
            self.sync_script(server, deployed_only=True)
        return self.list()

    def delete(self, server_id):
        self.find(server_id)
        listing = self.list()
        items = [item for item in listing["items"] if item["id"] != server_id]
        write_json(self.path, items)
        if listing["active"] == server_id:
            self.settings.set(active_server="", connect_direct=False)
        return self.list()

    def sync_script(self, server, deployed_only=False):
        game = self.mode.game_dir(optional=True)
        if game and (not deployed_only or (game / "bf1_no_drm.exe").is_file()):
            atomic_bytes(game / "_JoinServer.bat", self.script(server))

    def set_active(self, server_id):
        server = self.find(server_id)
        self.sync_script(server, deployed_only=True)
        self.settings.set(active_server=server_id, connect_direct=True)
        return self.list()

    def import_bat(self, path):
        path = Path(path)
        if path.stat().st_size > 64 * 1024:
            raise ValueError("批处理文件超出 64 KB")
        text = decode_text(path.read_bytes())[0]
        found = re.search(r'-Client\.ServerIp\s+"?(\[[0-9a-f:]+\]|[A-Za-z0-9.-]+):(\d{1,5})(?=[\s"&]|$)', text, re.I)
        if not found:
            raise ValueError("未找到 -Client.ServerIp host:port")
        return self.save(dict(name=path.stem, host=found[1], port=found[2], note="从 .bat 导入"))

    def ping(self, server_id):
        server = self.find(server_id)
        start = time.monotonic()
        try:
            with socket.create_connection((server["host"], server["port"]), timeout=3):
                return {"reachable": True, "ms": round((time.monotonic() - start) * 1000)}
        except OSError as exc:
            return {"reachable": False, "detail": str(exc)}
