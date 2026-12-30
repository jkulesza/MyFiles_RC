"""Drag a window to the left or right edge to fill that half of the screen."""
import cairo
from gi.repository import Gdk, GLib, Gtk

from common import hexrgb
from ui import rounded


class Preview(Gtk.Window):
    """Shows where the window will go; clicks pass through it."""

    def __init__(self, kit):
        super().__init__(type=Gtk.WindowType.POPUP)
        self.kit = kit
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_app_paintable(True)
        self.get_style_context().add_class("shell")
        self.clear = self.is_composited()
        if self.clear:
            self.set_visual(self.get_screen().get_rgba_visual())
        self.connect("draw", self._draw)
        self.realize()
        self.get_window().input_shape_combine_region(cairo.Region(), 0, 0)

    def place(self, x, y, w, h):
        self.size = w, h
        gw = self.get_window()
        gw.move_resize(x, y, w, h)
        if not self.clear:              # no compositor: just an outline
            t = self.kit.px(4)
            ring = cairo.Region(cairo.RectangleInt(0, 0, w, h))
            ring.subtract(cairo.RectangleInt(t, t, w - 2 * t, h - 2 * t))
            gw.shape_combine_region(ring, 0, 0)
        self.show()
        gw.raise_()
        self.queue_draw()

    def _draw(self, _w, c):
        col, r = hexrgb(self.kit.t.accent), self.kit.px(10)
        c.set_operator(cairo.OPERATOR_SOURCE)
        if not self.clear:
            c.set_source_rgb(*col)
            c.paint()
            return True
        c.set_source_rgba(0, 0, 0, 0)
        c.paint()
        w, h = self.size
        rounded(c, 1, 1, w - 2, h - 2, r)
        c.set_source_rgba(*col, .22)
        c.fill_preserve()
        c.set_source_rgba(*col, .8)
        c.set_line_width(2)
        c.stroke()
        return True


class Snap:
    """Notices windows being dragged, by title bar or by their own header."""

    def __init__(self, shell):
        self.shell, self.kit = shell, shell.kit
        self.win = self.zone = self.preview = None
        self.known = {}         # window -> last geometry
        self.grip = (0, 0)

    def watch(self, win):
        self.known[win.get_xid()] = win.get_geometry()
        win.connect("geometry-changed", self._moved)

    def forget(self, win):
        self.known.pop(win.get_xid(), None)

    def pointer(self):
        root = Gdk.get_default_root_window()
        dev = self.shell.disp.get_default_seat().get_pointer()
        _w, x, y, mods = root.get_device_position(dev)
        return x, y, bool(mods & Gdk.ModifierType.BUTTON1_MASK)

    def _moved(self, win):
        new = tuple(win.get_geometry())
        old = self.known.get(win.get_xid())
        self.known[win.get_xid()] = new
        if (self.win or not old or tuple(old[2:]) != new[2:]
                or tuple(old[:2]) == new[:2]):
            return              # resized, or nothing to do
        x, y, down = self.pointer()
        if (not down or win.is_fullscreen()
                or not (new[0] - 40 <= x <= new[0] + new[2] + 40
                        and new[1] - 40 <= y <= new[1] + new[3] + 40)):
            return
        self.win, self.grip = win, (x - new[0], y - new[1])
        GLib.timeout_add(16, self._poll)

    def held(self, x, y):
        """Still following the pointer?  (Not after Escape, or a resize.)"""
        g = self.known.get(self.win.get_xid())
        slack = self.kit.px(40)
        return bool(g) and (abs(x - g[0] - self.grip[0]) < slack
                            and abs(y - g[1] - self.grip[1]) < slack)

    def _poll(self):
        x, y, down = self.pointer()
        m = self.kit.mon
        zone = None
        if m.y <= y < m.y + m.height:
            if m.x <= x <= m.x + 2:
                zone = 0
            elif m.x + m.width - 3 <= x < m.x + m.width:
                zone = 1
        if down:
            if zone != self.zone:
                self.zone = zone
                self.show()
            return True
        # Let go: fvwm needs a moment to finish its own move.
        win, zone = self.win, self.zone if self.held(x, y) else None
        self.zone = None
        self.show()
        self.win = None
        if zone is not None and win.get_xid() in self.known:
            GLib.timeout_add(60, lambda: self.shell.fv.send(
                f"MacTile 50 100 {50 * zone} 0", win.get_xid()) and False)
        return False

    def show(self):
        if self.zone is None:
            if self.preview:
                self.preview.destroy()
                self.preview = None
            return
        if not self.preview:
            self.preview = Preview(self.kit)
        m, gap = self.kit.mon, self.kit.px(5)
        top, bottom = self.shell.work_area()
        w = m.width // 2
        self.preview.place(m.x + self.zone * w + gap, top + gap,
                           w - 2 * gap, bottom - top - 2 * gap)
