"""Scroll direction of touchpads (natural_scrolling in settings.ini)."""
import re
import subprocess

from gi.repository import Gdk, GLib

import system

PROP = "libinput Natural Scrolling Enabled"


def xinput(*args):
    return subprocess.run(["xinput", *args], text=True, capture_output=True,
                          timeout=5).stdout


def set_natural(on):
    """Apply to every touchpad; mice keep their direction."""
    try:
        for dev in xinput("list", "--id-only").split():
            dev = re.sub(r"\D", "", dev)        # detached ones are marked "~"
            props = xinput("list-props", dev) if dev else ""
            # Only touchpads can be tapped.
            if "libinput Tapping Enabled (" in props and PROP + " (" in props:
                xinput("set-prop", dev, PROP, "1" if on else "0")
    except (OSError, subprocess.SubprocessError) as e:
        print("MacShell: scroll direction:", e)


class Scrolling:
    """Sets the direction now, and again when a touchpad (re)appears."""

    def __init__(self, on):
        self.on, self.timer = on, 0
        self.seat = Gdk.Display.get_default().get_default_seat()
        self.seat.connect("device-added", self._added)
        self._apply()

    def _added(self, *_a):
        if not self.timer:
            self.timer = GLib.timeout_add(300, self._apply)

    def _apply(self):
        self.timer = 0
        system.background(lambda: set_natural(self.on))
        return False
