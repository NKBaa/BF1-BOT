from __future__ import annotations

import os
import shutil
import sqlite3
from datetime import datetime
from pathlib import Path

from .common import FileTransaction


class GameStorage:
    def __init__(self, root, mode):
        self.directory = Path(root) / "backups/db_backups"
        self.mode = mode

    def status(self):
        game = self.mode.game_dir(optional=True)
        return {"db": bool(game and (game / "BF1Offline.db").is_file()),
                "license_cache": bool(game and (game / "license_cache.txt").is_file()),
                "backups": sorted((p.name for p in self.directory.glob("*.db") if p.is_file()), reverse=True)}

    def backup(self):
        game = self.mode.game_dir()
        source = game / "BF1Offline.db"
        if not source.is_file():
            raise ValueError("当前没有 BF1Offline.db 存档")
        self.directory.mkdir(parents=True, exist_ok=True)
        target = self.directory / datetime.now().strftime("BF1Offline_%Y%m%d_%H%M%S_%f.db")
        temporary = target.with_suffix(".tmp")
        try:
            database = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
            copy = sqlite3.connect(temporary)
            try:
                database.backup(copy)
                copy.commit()
            finally:
                copy.close()
                database.close()
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)
        return target.name

    def replace(self, backup=None):
        if self.mode.running()[0]:
            raise ValueError("请先关闭游戏再还原或重置存档")
        if backup is not None and backup not in self.status()["backups"]:
            raise ValueError("所选存档备份不存在")
        game = self.mode.game_dir()
        current = game / "BF1Offline.db"
        if current.exists():
            self.backup()
        self.directory.mkdir(parents=True, exist_ok=True)
        journal = self.directory / "restore_transaction.json"
        FileTransaction.recover(journal)
        archive = self.directory / datetime.now().strftime(".replaced-%Y%m%d_%H%M%S_%f")
        temporary = archive / "replacement"
        try:
            if backup is not None:
                archive.mkdir()
                shutil.copy2(self.directory / backup, temporary)
            with FileTransaction(journal) as tx:
                for name in ("BF1Offline.db", "BF1Offline.db-shm", "BF1Offline.db-wal", "BF1Offline.db-journal"):
                    if (game / name).exists():
                        tx.move(game / name, archive / name)
                if backup is not None:
                    tx.move(temporary, current)
        finally:
            if not journal.exists() and archive.exists():
                shutil.rmtree(archive)
        return self.status()

    def clear_license(self):
        if self.mode.running()[0]:
            raise ValueError("请先关闭游戏再清理授权缓存")
        (self.mode.game_dir() / "license_cache.txt").unlink(missing_ok=True)
        return self.status()
