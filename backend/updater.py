from __future__ import annotations

import hashlib
import os
import re
import shutil
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path, PurePosixPath

from .common import FileTransaction, download, https_url, read_json, remote_json, write_json

PATCH_FILES = {"webui/index.html", "webui/style.css", "webui/app.js", "webui/bg_bf1.jpg",
               "data/v04_notes.txt", "CHANGELOG.md"}
MAX_PATCH = 64 * 1024 * 1024


def version_tuple(version):
    if not isinstance(version, str) or not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", version):
        raise ValueError("版本号必须采用 n.n.n 格式")
    return tuple(map(int, version.split(".")))


class Updater:
    def __init__(self, root, assets, jobs):
        self.root, self.assets, self.jobs = Path(root), Path(assets), jobs
        self.overlay = self.root / "updated_client"
        self.journal = self.root / "backups/update_transaction.json"
        self.bundled = read_json(self.assets / "version.json")
        self.candidate = None

    def asset(self, relative):
        override = self.overlay / relative
        return override if relative in PATCH_FILES and override.is_file() else self.assets / relative

    def current(self):
        return read_json(self.overlay / "version.json", self.bundled)

    def backups(self):
        return sorted((p for p in (self.root / "backups").glob("update_backup_*") if p.is_dir()), reverse=True)

    def status(self):
        return {"current": self.current(), "available": self.candidate, "rollback": bool(self.backups()),
                "job": self.jobs.snapshot()}

    def check(self):
        self.candidate = None
        remote = remote_json(self.bundled["update_manifest"])
        if version_tuple(remote["version"]) > version_tuple(self.current()["version"]) and remote.get("patch"):
            patch = remote["patch"]
            https_url(patch["url"])
            if not re.fullmatch(r"[0-9a-fA-F]{64}", patch["sha256"]) or not 0 < patch["size"] <= MAX_PATCH:
                raise ValueError("远端更新清单缺少有效大小或 SHA-256")
            self.candidate = {"version": remote["version"], "notes": str(remote.get("notes", "")), "patch": patch}
        return self.status()

    def apply_remote(self):
        candidate = self.candidate
        if not candidate:
            raise ValueError("请先检查可用更新")

        def task(job):
            patch = candidate["patch"]
            with tempfile.TemporaryDirectory(dir=self.root) as stage:
                archive = Path(stage) / "client_patch.zip"
                download(patch["url"], archive, {**patch, "name": "客户端补丁"}, job)
                self.apply(archive, job, candidate["version"])
            self.candidate = None

        return self.jobs.start("正在更新客户端", task)

    def apply_local(self, path):
        return self.jobs.start("正在应用本地补丁", lambda job: self.apply(Path(path), job))

    def apply(self, path, job, expected=None):
        FileTransaction.recover(self.journal)
        if path.stat().st_size > MAX_PATCH:
            raise ValueError("客户端增量补丁大小不能超过 64 MB")
        self.journal.parent.mkdir(parents=True, exist_ok=True)
        working = Path(tempfile.mkdtemp(prefix=".update-", dir=self.journal.parent))
        stage = working / "new"
        backup = self.journal.parent / datetime.now().strftime("update_backup_%Y%m%d_%H%M%S_%f")
        committed = False
        try:
            with zipfile.ZipFile(path) as bundle:
                if len(bundle.infolist()) > 30:
                    raise ValueError("补丁 ZIP 文件数超出限制")
                if bundle.getinfo("patch_manifest.json").file_size > 64 * 1024:
                    raise ValueError("补丁清单超出大小限制")
                import json
                manifest = json.loads(bundle.read("patch_manifest.json"))
                next_version = manifest["version"]
                if version_tuple(next_version) <= version_tuple(self.current()["version"]) or (expected and expected != next_version):
                    raise ValueError("补丁版本必须高于当前版本并与更新清单一致")
                if manifest.get("base_version", self.current()["version"]) != self.current()["version"]:
                    raise ValueError("补丁的基础版本与当前客户端不一致")
                entries = manifest["files"]
                if not isinstance(entries, dict) or not entries or entries.keys() - PATCH_FILES:
                    raise ValueError("补丁包含不受支持的客户端资源")
                if sum(bundle.getinfo(name).file_size for name in entries) > MAX_PATCH:
                    raise ValueError("补丁解压后超出大小限制")
                for name, digest in entries.items():
                    if job.cancel.is_set():
                        raise InterruptedError("任务已取消")
                    if PurePosixPath(name).as_posix() != name or bundle.namelist().count(name) != 1:
                        raise ValueError("补丁包含重复资源")
                    data = bundle.read(name)
                    if hashlib.sha256(data).hexdigest().lower() != str(digest).lower():
                        raise ValueError("补丁资源 SHA-256 不匹配 " + name)
                    target = stage / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(data)
            write_json(stage / "version.json", {**self.current(), "version": next_version})
            with FileTransaction(self.journal, job.report) as tx:
                if self.overlay.exists():
                    tx.move(self.overlay, backup)
                    shutil.copytree(backup, working / "combined")
                else:
                    backup.mkdir()
                    (working / "combined").mkdir()
                shutil.copytree(stage, working / "combined", dirs_exist_ok=True)
                tx.move(working / "combined", self.overlay)
            committed = True
        finally:
            if not self.journal.exists():
                shutil.rmtree(working, ignore_errors=True)
                if not committed and backup.is_dir() and not any(backup.iterdir()):
                    backup.rmdir()

    def rollback(self):
        def task(job):
            FileTransaction.recover(self.journal)
            backups = self.backups()
            if not backups:
                raise ValueError("没有可用的更新备份")
            removed = self.journal.parent / ".rollback_discard"
            if removed.exists():
                shutil.rmtree(removed)
            with FileTransaction(self.journal, job.report) as tx:
                if self.overlay.exists():
                    tx.move(self.overlay, removed)
                tx.move(backups[0], self.overlay)
            if removed.exists():
                shutil.rmtree(removed)
            self.candidate = None

        return self.jobs.start("正在回滚客户端", task)
