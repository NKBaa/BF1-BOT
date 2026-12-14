from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

CHUNK = 4 * 1024 * 1024
MIRRORS = ("https://ghfast.top/", "https://gh-proxy.com/", "")


def read_json(path, default=None):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else default


def atomic_bytes(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def write_json(path, value):
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def sha256(path, progress=None, cancel=None):
    digest = hashlib.sha256()
    done = 0
    with Path(path).open("rb") as stream:
        while block := stream.read(CHUNK):
            if cancel and cancel.is_set():
                raise InterruptedError("任务已取消，可再次下载继续")
            digest.update(block)
            done += len(block)
            if progress:
                progress(done)
    return digest.hexdigest().upper()


def valid_file(path, entry, full=True):
    path = Path(path)
    return (path.is_file() and path.stat().st_size == entry["size"]
            and (not full or sha256(path) == entry["sha256"].upper()))


def decode_text(raw):
    for encoding in ("utf-8-sig", "gb18030"):
        try:
            output_encoding = "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") else "utf-8" if encoding == "utf-8-sig" else encoding
            return raw.decode(encoding), output_encoding
        except UnicodeDecodeError:
            continue
    raise ValueError("文件编码无法识别，请使用 UTF-8 或 GB18030")


def https_url(url):
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("下载地址必须是 HTTPS URL")
    return url


def remote_json(url):
    errors = []
    for mirror in MIRRORS:
        try:
            request = Request(mirror + https_url(url), headers={"User-Agent": "BF1-BOT/1.0.0"})
            with urlopen(request, timeout=15) as response:
                raw = response.read(1024 * 1024 + 1)
                if len(raw) > 1024 * 1024:
                    raise ValueError("远端清单超出大小限制")
                return json.loads(raw)
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("镜像与 GitHub 直连均未成功，请稍后重试。" + errors[-1])


def download(url, destination, entry, job):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if valid_file(destination, entry):
        return
    partial = destination.with_suffix(destination.suffix + ".partial")
    errors = []
    for mirror in MIRRORS:
        try:
            if job.cancel.is_set():
                raise InterruptedError("任务已取消，可再次下载继续")
            offset = partial.stat().st_size if partial.exists() else 0
            if offset >= entry["size"]:
                if valid_file(partial, entry):
                    os.replace(partial, destination)
                    return
                partial.unlink()
                offset = 0
            headers = {"User-Agent": "BF1-BOT/1.0.0", "Accept-Encoding": "identity"}
            if offset:
                headers["Range"] = f"bytes={offset}-"
            with urlopen(Request(mirror + https_url(url), headers=headers), timeout=25) as response:
                if response.status == 206:
                    if not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                        raise ValueError("下载服务器返回了错误的续传位置")
                else:
                    offset = 0
                done = offset
                with partial.open("ab" if offset else "wb") as stream:
                    while block := response.read(CHUNK):
                        if job.cancel.is_set():
                            raise InterruptedError("任务已取消，可再次下载继续")
                        done += len(block)
                        if done > entry["size"]:
                            raise ValueError("下载内容超出清单大小")
                        stream.write(block)
                        job.report(f"下载 {entry['name']}", done, entry["size"])
            job.report(f"校验 {entry['name']}", 0, entry["size"])
            digest = sha256(partial, lambda n: job.report("校验分卷", n, entry["size"]), job.cancel)
            if partial.stat().st_size != entry["size"] or digest != entry["sha256"].upper():
                partial.unlink()
                raise ValueError("下载文件校验失败")
            os.replace(partial, destination)
            return
        except InterruptedError:
            raise
        except Exception as exc:
            errors.append(str(exc))
    raise RuntimeError("下载失败，已保留续传文件。" + errors[-1])


class Settings:
    def __init__(self, root):
        self.path = Path(root) / "data/settings.json"
        self.lock = threading.RLock()
        self.data = read_json(self.path, {})

    def get(self, key, default=None):
        with self.lock:
            return self.data.get(key, default)

    def set(self, **values):
        with self.lock:
            updated = {**self.data, **values}
            write_json(self.path, updated)
            self.data = updated


class Jobs:
    """One mutation job at a time, with cancellation and observable failures."""
    def __init__(self, mutation_lock, log):
        self.lock = threading.RLock()
        self.mutation_lock = mutation_lock
        self.log = log
        self.cancel = threading.Event()
        self.sequence = 0
        self.state = {"running": False, "phase": "idle", "message": "就绪", "done": 0, "total": 0}

    def snapshot(self):
        with self.lock:
            return dict(self.state)

    def report(self, message, done=0, total=0):
        with self.lock:
            self.state.update(message=message, done=done, total=total)

    def start(self, kind, action):
        with self.lock:
            if self.state["running"]:
                raise ValueError("请等待当前任务完成")
            self.cancel.clear()
            self.sequence += 1
            self.state = dict(id=self.sequence, running=True, kind=kind, phase="running", message="准备中", done=0, total=0)

        def run():
            try:
                with self.mutation_lock:
                    action(self)
                with self.lock:
                    self.state.update(phase="complete", message="任务完成", done=1, total=1)
                self.log(f"{kind} 完成")
            except InterruptedError as exc:
                with self.lock:
                    self.state.update(phase="cancelled", message=str(exc))
                self.log(str(exc))
            except Exception as exc:
                with self.lock:
                    self.state.update(phase="error", message=str(exc))
                self.log(f"{kind} 失败 · {exc}")
            finally:
                with self.lock:
                    self.state["running"] = False

        threading.Thread(target=run, daemon=True, name=kind).start()
        return self.snapshot()


class FileTransaction:
    """Persist each move before touching files so interrupted switches can roll back."""
    def __init__(self, journal, report=None):
        self.journal = Path(journal)
        self.moves = []
        self.report = report or (lambda *args: None)

    def move(self, source, target):
        source, target = Path(source), Path(target)
        if target.exists():
            raise ValueError(f"目标已存在，未覆盖 {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        self.moves.append([str(source.resolve()), str(target.resolve())])
        write_json(self.journal, self.moves)
        self._move(source, target)

    def copy(self, source, target):
        """Stage a copy so rollback also removes files introduced by this transaction."""
        source, target = Path(source), Path(target)
        staged = self.journal.parent / ".transaction_copies" / secrets_name()
        staged.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, staged)
        self.move(staged, target)

    def _move(self, source, target):
        try:
            os.replace(source, target)
        except OSError as exc:
            if exc.errno != 18 and getattr(exc, "winerror", None) != 17:
                raise
            temporary = target.with_name(target.name + ".bf1-transfer")
            try:
                total, done = source.stat().st_size, 0
                with source.open("rb") as src, temporary.open("wb") as dst:
                    while block := src.read(CHUNK):
                        dst.write(block)
                        done += len(block)
                        self.report("跨盘复制 " + source.name, done, total)
                    dst.flush()
                    os.fsync(dst.fileno())
                shutil.copystat(source, temporary)
                os.replace(temporary, target)
                source.unlink()
            finally:
                temporary.unlink(missing_ok=True)

    def rollback(self):
        for source, target in reversed(self.moves):
            source, target = Path(source), Path(target)
            if target.exists():
                if source.exists():
                    if source.stat().st_size != target.stat().st_size or sha256(source) != sha256(target):
                        raise RuntimeError(f"事务恢复遇到冲突，请保留文件并检查 {self.journal}")
                    target.unlink()
                else:
                    source.parent.mkdir(parents=True, exist_ok=True)
                    self._move(target, source)
        self.journal.unlink(missing_ok=True)

    def __enter__(self):
        return self

    def __exit__(self, kind, value, traceback):
        if kind:
            self.rollback()
        else:
            self.journal.unlink(missing_ok=True)

    @classmethod
    def recover(cls, journal):
        if Path(journal).exists():
            transaction = cls(journal)
            transaction.moves = read_json(journal)
            transaction.rollback()


def secrets_name():
    import secrets
    return secrets.token_hex(12)
