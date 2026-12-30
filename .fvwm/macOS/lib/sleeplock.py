"""Lock the screen before the computer sleeps, however that was started."""
import os

from gi.repository import Gio, GLib

LOGIN = "org.freedesktop.login1"
PATH = "/org/freedesktop/login1"
MANAGER = LOGIN + ".Manager"
WAIT = 4000         # ms; logind allows 5 seconds before sleeping regardless


class SleepLock:
    """Holds a logind "delay" lock, let go only once the screen is locked."""

    def __init__(self, lock):
        self.lock, self.fd, self.waited = lock, None, 0
        self.bus = Gio.bus_get_sync(Gio.BusType.SYSTEM)
        self.bus.signal_subscribe(LOGIN, MANAGER, "PrepareForSleep", PATH,
                                  None, Gio.DBusSignalFlags.NONE, self._sleep)
        self.hold()

    def hold(self):
        if self.fd is not None:
            return
        try:
            _r, fds = self.bus.call_with_unix_fd_list_sync(
                LOGIN, PATH, MANAGER, "Inhibit",
                GLib.Variant("(ssss)", ("sleep", "MacShell",
                                        "Lock the screen", "delay")),
                None, Gio.DBusCallFlags.NONE, 2000, None, None)
            self.fd = fds.steal_fds()[0]
        except GLib.Error as e:
            print("MacShell: cannot delay sleep to lock:", e.message)

    def release(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def active(self):
        """False once the login screen has taken over the display."""
        try:
            return self.bus.call_sync(
                LOGIN, PATH + "/session/auto",
                "org.freedesktop.DBus.Properties", "Get",
                GLib.Variant("(ss)", (LOGIN + ".Session", "Active")),
                None, Gio.DBusCallFlags.NONE, 500, None).unpack()[0]
        except GLib.Error:
            return True

    def _sleep(self, _bus, _sender, _path, _iface, _signal, args):
        if not args.unpack()[0]:        # just woke up
            self.hold()
            return
        if not self.active():           # already locked
            self.release()
            return
        self.lock()
        self.waited = 0
        GLib.timeout_add(100, self._wait)

    def _wait(self):
        self.waited += 100
        if self.waited < WAIT and self.active():
            return True
        self.release()
        return False
