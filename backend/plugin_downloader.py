from __future__ import annotations

import concurrent.futures
import hashlib
import os
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path, PurePosixPath
from urllib.parse import quote
from urllib.request import Request, urlopen

from .common import MIRRORS, read_json, sha256, valid_file

RELEASE = "https://api.github.com/repos/NKBaa/BF1-BOT-Plugins/releases/tags/v0.4-alpha"
ASSET = "https://github.com/NKBaa/BF1-BOT-Plugins/releases/download/v0.4-alpha/"


class PluginDownloader:
    def __init__(self, root, jobs, log):
        self.root, self.jobs, self.log = Path(root), jobs, log
        self.plugin = self.root / "payload_v04"
        self.data = self.root / "data"
        self.manifest_path = self.data / "plugin_manifest.json"
        self.local_manifest = read_json(self.manifest_path)
        self.import_thread = None
        self.verified_cache = {}
        self.game_dir = lambda: None

    def manifest(self):
        local = self.local_manifest
        try:
            import json
            errors = []
            for mirror in MIRRORS:
                try:
                    with urlopen(Request(mirror + RELEASE, headers={"User-Agent": "BF1-BOT/1.0.0",
                                                                       "Accept": "application/vnd.github+json"}),
                                 timeout=12) as response:
                        payload = json.loads(response.read(1024 * 1024))
                    release = next((item for item in payload.get("assets", [])
                                    if item["name"] == "plugin_manifest.json"), None)
                    if not release:
                        raise ValueError("Release 尚未附加插件清单")
                    request = Request(release.get("browser_download_url", ASSET + "plugin_manifest.json"),
                                      headers={"User-Agent": "BF1-BOT/1.0.0"})
                    with urlopen(request, timeout=20) as response:
                        candidate = json.loads(response.read(1024 * 1024))
                    if candidate.get("source_zip_sha256") != local.get("source_zip_sha256") or candidate.get("files") != local.get("files") or candidate.get("parts") != local.get("parts"):
                        raise ValueError("在线清单与客户端内置 SHA-256 基线不一致")
                    return candidate
                except Exception as exc:
                    errors.append(str(exc))
            raise RuntimeError("无法读取正式插件 Release。" + errors[-1])
        except Exception as exc:
            if not local:
                raise
            self.log("在线插件清单暂不可用 · " + str(exc))
            return local

    def verified_payload(self):
        if not self.local_manifest:
            return False, ["plugin_manifest.json"]
        missing = []
        game = self.game_dir()
        for entry in self.local_manifest["files"]:
            path = self.plugin / entry["name"]
            if game and (game / entry["name"]).exists() and entry["name"] not in ("config.txt", "_JoinServer.bat"):
                path = game / entry["name"]
            try:
                if entry["name"] == "_JoinServer.bat" and not path.exists() and game:
                    path = game / entry["name"]
                if entry["name"] == "_JoinServer.bat" and path.exists():
                    ok = True
                else:
                    stat = path.stat()
                    signature = (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
                    ok = self.verified_cache.get(signature)
                    if ok is None:
                        ok = valid_file(path, entry)
                        self.verified_cache[signature] = ok
            except OSError:
                ok = False
            if not ok:
                missing.append(entry["name"])
        return not missing, missing

    def _verify_plugin(self, job=None):
        missing = []
        for index, entry in enumerate(self.local_manifest["files"], 1):
            path = self.plugin / entry["name"]
            try:
                okay = (path.is_file() and path.stat().st_size == entry["size"] and
                        sha256(path, (lambda n, e=entry: job.report("校验 " + e["name"], n, e["size"])) if job else None,
                               job.cancel if job else None) == entry["sha256"].upper())
            except OSError:
                okay = False
            if not okay:
                missing.append(entry["name"])
        return not missing, missing

    def status(self):
        verified, missing = self.verified_payload()
        job = self.jobs.snapshot()
        return {**job, "plugin_ready": verified, "missing_files": missing,
                "parts": [{"name": entry["name"], "size": entry["size"],
                           "downloaded": max(0, (self.data / ".plugin_cache" / entry["name"]).stat().st_size)
                           if (self.data / ".plugin_cache" / entry["name"]).exists() else 0}
                          for entry in self.local_manifest.get("parts", [])]}

    def start(self):
        def task(job):
            manifest = self.manifest()
            cache = self.data / ".plugin_cache"
            cache.mkdir(parents=True, exist_ok=True)
            parts = manifest["parts"]

            def fetch(entry):
                from .common import download
                download(ASSET + quote(entry["name"]), cache / entry["name"], entry, job)

            with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
                futures = [pool.submit(fetch, item) for item in parts]
                for future in futures:
                    future.result()
            archive = cache / manifest["source_zip"]
            digest = hashlib.sha256()
            total = sum(item["size"] for item in parts)
            done = 0
            with archive.open("wb") as output:
                for item in parts:
                    part = cache / item["name"]
                    if sha256(part, cancel=job.cancel) != item["sha256"].upper():
                        raise ValueError("分卷校验失败 " + item["name"])
                    with part.open("rb") as source:
                        while block := source.read(4 * 1024 * 1024):
                            if job.cancel.is_set():
                                raise InterruptedError("任务已取消")
                            output.write(block)
                            digest.update(block)
                            done += len(block)
                            job.report("合并插件分卷", done, total)
            if archive.stat().st_size != manifest["source_zip_size"] or digest.hexdigest().upper() != manifest["source_zip_sha256"].upper():
                archive.unlink(missing_ok=True)
                raise ValueError("插件压缩包大小或 SHA-256 不匹配")
            self._extract(archive, job, manifest)

        return self.jobs.start("正在下载插件", task)

    def import_zip(self, source):
        source = Path(source).expanduser().resolve()
        if not source.is_file() or source.stat().st_size != self.local_manifest["source_zip_size"]:
            raise ValueError("所选文件大小与 v0.4 插件基线不符")

        def task(job):
            if sha256(source, cancel=job.cancel) != self.local_manifest["source_zip_sha256"].upper():
                raise ValueError("压缩包 SHA-256 不匹配，已拒绝导入")
            self._extract(source, job, self.local_manifest)

        return self.jobs.start("正在导入插件", task)

    def import_dialog(self, window):
        if self.import_thread and self.import_thread.is_alive():
            raise ValueError("已有文件选择窗口打开")

        def show():
            try:
                result = window.create_file_dialog(window.OPEN_DIALOG, allow_multiple=False,
                                                   file_types=("BF1 v0.4 插件 (*.zip)", "*.zip"))
                if result:
                    self.import_zip(result[0])
            except Exception as exc:
                self.log("本地导入失败 · " + str(exc))

        self.import_thread = threading.Thread(target=show, daemon=True)
        self.import_thread.start()
        return {"ok": True, "msg": "请选择 BF1BOT_5161504_Alpha_v0.4.zip"}

    def _extract(self, archive, job, manifest):
        expected = {entry["name"]: entry for entry in manifest["files"]}
        self.plugin.parent.mkdir(parents=True, exist_ok=True)
        stage = Path(tempfile.mkdtemp(prefix=".payload_v04-", dir=self.root))
        try:
            with zipfile.ZipFile(archive) as bundle:
                matches = {}
                for item in bundle.infolist():
                    if item.is_dir():
                        continue
                    name = PurePosixPath(item.filename.replace("\\", "/")).name
                    if name not in expected or item.file_size != expected[name]["size"]:
                        continue
                    if item.external_attr >> 16 & 0o170000 == 0o120000:
                        raise ValueError("压缩包包含符号链接")
                    if name in matches:
                        raise ValueError("压缩包存在同名文件 " + name)
                    matches[name] = item
                if set(matches) != set(expected):
                    raise ValueError("压缩包文件清单不完整")
                for name, entry in expected.items():
                    if job.cancel.is_set():
                        raise InterruptedError("任务已取消")
                    digest, size, target = hashlib.sha256(), 0, stage / name
                    with bundle.open(matches[name]) as source, target.open("xb") as destination:
                        while block := source.read(4 * 1024 * 1024):
                            size += len(block)
                            if size > entry["size"]:
                                raise ValueError("插件文件超出基线大小 " + name)
                            digest.update(block)
                            destination.write(block)
                            job.report("解压并校验 " + name, size, entry["size"])
                    if size != entry["size"] or digest.hexdigest().upper() != entry["sha256"].upper():
                        raise ValueError("插件文件 SHA-256 不匹配 " + name)
            old = self.root / "payload_v04_previous"
            if self.plugin.exists():
                if old.exists():
                    shutil.rmtree(old)
                os.replace(self.plugin, old)
            try:
                os.replace(stage, self.plugin)
            except Exception:
                if old.exists() and not self.plugin.exists():
                    os.replace(old, self.plugin)
                raise
            if old.exists():
                shutil.rmtree(old)
        finally:
            if stage.exists():
                shutil.rmtree(stage, ignore_errors=True)
