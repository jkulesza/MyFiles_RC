"""Find files by name in the home folder, using only find(1)."""
import os
import re
import subprocess
import time

from gi.repository import GLib

SKIP = [".*", "node_modules", "__pycache__"]
LIMIT = 400


class FileSearch:
    """One search at a time; starting another abandons the one before."""

    def __init__(self, done):
        self.done, self.proc, self.timer = done, None, 0

    def start(self, text):
        self.stop()
        self.timer = GLib.timeout_add(120, self._run, text)

    def stop(self):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0
        if self.proc:
            self.proc.kill()
            self.proc.wait()
            self.proc.stdout.close()
            GLib.source_remove(self.watch)
            self.proc = None

    def _run(self, text):
        self.timer = 0
        home = os.path.expanduser("~")
        cmd = ["find", home, "-mindepth", "1", "-xdev", "("]
        for s in SKIP:
            cmd += ["-name", s, "-o"]
        cmd[-1:] = [")", "-prune", "-o"]
        for word in text.split():
            cmd += ["-iname", "*" + re.sub(r"([][*?\\])", r"\\\1", word) + "*"]
        cmd += ["-printf", "%T@ %p\\0"]
        self.text, self.data, self.t0 = text.lower(), b"", time.monotonic()
        try:
            self.proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL)
        except OSError:
            return False
        os.set_blocking(self.proc.stdout.fileno(), False)
        self.watch = GLib.io_add_watch(
            self.proc.stdout.fileno(), GLib.PRIORITY_DEFAULT_IDLE,
            GLib.IO_IN | GLib.IO_HUP, self._read)
        return False

    def _read(self, fd, _cond):
        chunk = os.read(fd, 65536)
        self.data += chunk
        if (chunk and self.data.count(b"\0") < LIMIT
                and time.monotonic() - self.t0 < 5):
            return True
        found = []
        for rec in self.data.split(b"\0")[:-1]:
            when, _, path = rec.partition(b" ")
            path = os.fsdecode(path)
            name = os.path.basename(path).lower()
            stem = os.path.splitext(name)[0]
            rank = (0 if self.text in (name, stem) else
                    1 if name.startswith(self.text) else 2)
            found.append((rank, -float(when), path))
        self.proc.kill()
        self.proc.wait()
        self.proc.stdout.close()
        self.proc = None
        self.done([p for _r, _t, p in sorted(found)])
        return False
