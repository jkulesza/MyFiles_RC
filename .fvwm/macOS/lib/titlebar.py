"""The title bar that slides in under the menu bar in full screen."""
import os

import cairo
from gi.repository import Gdk, Gtk

from common import hexrgb

BUTTONS = ("close", "min", "zoom")


class FullTitle(Gtk.Window):
    """Stands in for fvwm's title bar, which full-screen windows do not have."""

    def __init__(self, shell, y):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell, self.kit = shell, shell.kit
        self.w, self.h = self.kit.mon.width, self.kit.t.title_h
        self.name, self.pressed = None, None
        self.set_title("Title Bar")
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_accept_focus(False)
        self.set_app_paintable(True)
        self.get_style_context().add_class("shell")
        self.set_size_request(self.w, self.h)
        self.move(self.kit.mon.x, y)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK
                        | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect("draw", self._draw)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)
        folder = os.environ.get("MAC_ASSETS", "")
        self.art = {}
        for b in BUTTONS:
            for state in ("up", "down"):
                try:
                    self.art[b, state] = cairo.ImageSurface.create_from_png(
                        os.path.join(folder, f"{b}-{state}.png"))
                except (cairo.Error, OSError):
                    pass

    def show_for(self, win):
        """Show the bar for a window, or hide it when given None."""
        if win and self.name != win.get_name():
            self.name = win.get_name()
            self.queue_draw()
        if bool(win) != self.get_visible():
            self.pressed = None
            self.set_visible(bool(win))
            if win:
                self.get_window().raise_()

    def _draw(self, _w, c):
        col = self.kit.t.c
        c.set_source_rgb(*hexrgb(col["title"]))
        c.paint()
        c.set_source_rgb(*hexrgb(col["title_line"]))
        c.rectangle(0, self.h - 1, self.w, 1)
        c.fill()
        for i, b in enumerate(BUTTONS):
            img = self.art.get((b, "down" if self.pressed == b else "up"))
            if img:
                c.set_source_surface(img, i * self.h, 0)
                c.paint()
        self.kit.text(c, self.name or "", self.w / 2, self.h / 2, 13,
                      hexrgb(col["title_fg"]), 600, .5, self.w // 2)
        return False

    def at(self, e):
        i = int(e.x // self.h)
        return BUTTONS[i] if (0 <= i < len(BUTTONS)
                              and 0 <= e.y < self.h) else None

    def _press(self, _w, e):
        if e.button == 1:
            self.pressed = self.at(e)
            self.queue_draw()
        return True

    def _release(self, _w, e):
        if e.button != 1:
            return True
        b, self.pressed = self.pressed, None
        self.queue_draw()
        win = self.shell.full_window()
        if b and b == self.at(e) and win:
            if b == "close":
                win.close(self.shell.now())
            elif b == "min":
                win.minimize()
            else:
                win.set_fullscreen(False)
        return True
