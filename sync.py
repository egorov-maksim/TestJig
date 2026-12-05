"""Pull activity files from the test jigs into SQLite.

Run one pass by hand with ``python sync.py`` (handy for testing connectivity),
or let the web app run it every ``sync_interval_seconds`` in the background.
"""
import fnmatch
import logging
import posixpath
import threading
from pathlib import Path

import models
import activity_parser
from config import load_config

log = logging.getLogger("smartwing.sync")
_lock = threading.Lock()


class SftpSource:
    """Reads files from a jig over SSH/SFTP (read-only)."""

    def __init__(self, jig, remote_dir):
        self.jig, self.remote_dir = jig, remote_dir
        self.client = self.sftp = None

    def __enter__(self):
        import paramiko

        self.client = paramiko.SSHClient()
        # Jigs sit on a private workshop network; accept their host keys on first use.
        self.client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        self.client.connect(
            self.jig["host"],
            port=self.jig.get("port", 22),
            username=self.jig.get("username"),
            password=self.jig.get("password"),
            timeout=10, banner_timeout=10, auth_timeout=10,
            look_for_keys=False, allow_agent=False,
        )
        self.sftp = self.client.open_sftp()
        self.sftp.get_channel().settimeout(30)
        return self

    def __exit__(self, *exc):
        if self.sftp:
            self.sftp.close()
        if self.client:
            self.client.close()

    def list_files(self):
        return [(a.filename, a.st_size, a.st_mtime) for a in self.sftp.listdir_attr(self.remote_dir)]

    def read(self, name):
        with self.sftp.open(posixpath.join(self.remote_dir, name), "rb") as f:
            return f.read()


class LocalSource:
    """Reads a local folder. Used for tests and for trying the app without a jig."""

    def __init__(self, jig, remote_dir):
        self.dir = Path(jig["local_dir"])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    def list_files(self):
        return [(p.name, p.stat().st_size, p.stat().st_mtime) for p in self.dir.iterdir() if p.is_file()]

    def read(self, name):
        return (self.dir / name).read_bytes()


def make_source(jig, cfg):
    cls = LocalSource if jig.get("local_dir") else SftpSource
    return cls(jig, cfg["remote_dir"])


def sync_jig(conn, jig, cfg):
    """Import new records from one jig. Returns the number of new records."""
    ip, new = jig["host"], 0
    with make_source(jig, cfg) as src:
        names = sorted(
            (n, s, m) for n, s, m in src.list_files()
            if fnmatch.fnmatch(n, cfg["file_pattern"])
        )
        for name, size, mtime in names:
            state = models.get_file_state(conn, ip, name)
            if state and state["size"] == size and state["mtime"] == mtime:
                continue  # unchanged since last pass
            text = src.read(name).decode("utf-8", errors="replace")
            records, malformed, complete = activity_parser.parse_text(text, name, ip)
            if malformed:
                log.warning("%s/%s: skipped %d malformed line(s)", ip, name, malformed)
            file_new = sum(models.insert_test(conn, r) for r in records)
            if complete:
                models.set_file_state(conn, ip, name, size, mtime)
            conn.commit()
            new += file_new
            if file_new:
                log.info("%s/%s: %d new record(s)", ip, name, file_new)
    return new


def sync_all(cfg):
    """One pass over every jig. A failing jig never stops the others.

    Returns ``{host: new_record_count_or_error_string}``, or None if a pass is
    already running.
    """
    if not _lock.acquire(blocking=False):
        return None
    try:
        conn = models.init_db(cfg["database"])
        results = {}
        for jig in cfg["jigs"]:
            try:
                n = sync_jig(conn, jig, cfg)
                models.set_sync_status(conn, jig["host"], new_records=n)
                results[jig["host"]] = n
            except Exception as exc:  # network, auth, missing folder, ...
                log.error("sync of %s failed: %s", jig["host"], exc)
                conn.rollback()
                models.set_sync_status(conn, jig["host"], error=str(exc) or type(exc).__name__)
                results[jig["host"]] = f"error: {exc}"
        conn.close()
        return results
    finally:
        _lock.release()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    config = load_config()
    if not config["jigs"]:
        raise SystemExit("No jigs configured: copy config.example.json to config.json first.")
    for host, outcome in (sync_all(config) or {}).items():
        print(f"{host}: {outcome}")
