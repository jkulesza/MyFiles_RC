"""Change the wallpaper at once, also from Xfce's Desktop settings window.

That window only stores its choices in Xfce's settings (xfconf) for Xfce's own
desktop program to act on.  Here the shell listens for them instead.
"""
import os
import shlex

from gi.repository import Gio, GLib

from common import ROOT, save_state
from system import spawn

STYLES = ["none", "centered", "tiled", "stretched", "scaled", "zoomed"]


class Wallpaper:
    def __init__(self, shell):
        self.shell, self.new = shell, {}
        self.timer = 0
        self.busy = self.again = False
        try:
            self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        except GLib.Error as e:
            print("MacShell: no Xfce wallpaper settings:", e.message)
            return
        self.bus.signal_subscribe(
            None, "org.xfce.Xfconf", "PropertyChanged", "/org/xfce/Xfconf",
            "xfce4-desktop", Gio.DBusSignalFlags.NONE, self._xfconf)

    def _xfconf(self, _bus, _from, _path, _iface, _sig, args):
        _channel, prop, value = args.unpack()
        if not prop.startswith("/backdrop/"):
            return
        name = prop.rsplit("/", 1)[1]
        if name == "last-image" and os.path.isfile(value):
            self.set(wallpaper=value)
        elif name == "image-style" and value in range(len(STYLES)):
            self.set(wallpaper_style=STYLES[value])
        elif name == "rgba1" and len(value) >= 3:
            self.set(wallpaper_color="#" + "".join(
                f"{round(255 * min(1, max(0, v))):02x}" for v in value[:3]))

    def set(self, **choices):
        """Remember e.g. wallpaper=path and show it; bursts are combined."""
        self.new.update(choices)
        if not self.timer:
            self.timer = GLib.timeout_add(150, self._apply)

    def _apply(self):
        self.timer = 0
        for key, value in self.new.items():
            save_state("general", key, value)
        self.new.clear()
        if self.busy:
            self.again = True
            return False
        mon = self.shell.kit.mon
        try:
            p = Gio.Subprocess.new(
                [os.path.join(ROOT, "bin", "macos-assets"),
                 str(mon.width), str(mon.height)],
                Gio.SubprocessFlags.STDOUT_PIPE)
        except GLib.Error as e:
            print("MacShell:", e.message)
            return False
        self.busy = True
        p.communicate_utf8_async(None, None, self._drawn)
        return False

    def _drawn(self, p, res):
        self.busy = False
        try:
            _ok, out, _err = p.communicate_utf8_finish(res)
        except GLib.Error as e:
            out = ""
            print("MacShell:", e.message)
        if self.again:                  # changed again in the meantime
            self.again = False
            self._apply()
            return
        for line in (out or "").splitlines():
            if line.startswith("InfoStoreAdd mac.assets "):
                folder = line.split('"')[1]
                os.environ["MAC_ASSETS"] = folder
                spawn("exec fvwm3-root --retain-pixmap "
                      + shlex.quote(os.path.join(folder, "wallpaper.png")))
                self.shell.kit.load_walls()
                self.shell.bar.queue_draw()
                self.shell.dock.queue_draw()
