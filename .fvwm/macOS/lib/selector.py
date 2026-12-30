"""Shift+Cmd+4: drag out part of the screen, or press Space for a window."""
from gi.repository import Gdk

from common import hexrgb
from ui import Popup, rounded


class Selector(Popup):
    """Covers the screen with a picture of itself, so nothing moves meanwhile."""

    def __init__(self, shell, pixbuf, copy):
        self.shell, self.pixbuf, self.to_clipboard = shell, pixbuf, copy
        k = shell.kit
        self.wins = [(w, self.frame(w)) for w in shell.stacked()]
        self.start = None               # where the drag began
        self.space = False              # Space held during a drag moves the box
        self.windows = False            # choosing a window
        self.over = None
        _d, x, y = shell.pointer()
        self.at = (x, y)
        super().__init__(k, pixbuf.get_width(), pixbuf.get_height(), 0, 0)
        self.connect("motion-notify-event", self._motion)
        self.connect("button-release-event", self._release)
        self.connect("key-release-event", self._key_up)
        self.connect("realize", self._ready)
        self.add_events(Gdk.EventMask.KEY_RELEASE_MASK)

    def frame(self, w):
        g = w.get_geometry()
        return g.xp, g.yp, g.widthp, g.heightp

    def _ready(self, _w):
        gw = self.get_window()
        self.shot = Gdk.cairo_surface_create_from_pixbuf(self.pixbuf, 1, gw)
        self.pointer_shape("crosshair")

    def pointer_shape(self, name):
        self.cursor = Gdk.Cursor.new_from_name(self.get_display(), name)
        self.get_window().set_cursor(self.cursor)

    # ---- geometry
    def box(self):
        (ax, ay), (bx, by) = self.start, self.at
        return (int(min(ax, bx)), int(min(ay, by)),
                int(abs(ax - bx)), int(abs(ay - by)))

    def find(self):
        x, y = self.at
        for w, (wx, wy, ww, wh) in self.wins:
            if wx <= x < wx + ww and wy <= y < wy + wh:
                return w, (wx, wy, ww, wh)
        return None

    # ---- events
    def _motion(self, _w, e):
        x = max(0, min(self.w, e.x_root))
        y = max(0, min(self.h, e.y_root))
        if self.start and self.space:
            self.start = (self.start[0] + x - self.at[0],
                          self.start[1] + y - self.at[1])
        self.at = (x, y)
        if self.windows:
            over = self.find()
            if over != self.over:
                self.over = over
                self.queue_draw()
        else:
            self.queue_draw()
        return True

    def _press(self, _w, e):
        if e.button != 1:
            self.close()
        elif e.type == Gdk.EventType.BUTTON_PRESS:
            self.at = (e.x_root, e.y_root)
            if self.windows:
                hit = self.find()
                self.close()
                if hit:
                    self.shell.shoot_window(hit[0], self.to_clipboard)
            else:
                self.start = self.at
        return True

    def _release(self, _w, e):
        if self.start and e.button == 1:
            self.at = (max(0, min(self.w, e.x_root)),
                       max(0, min(self.h, e.y_root)))
            x, y, w, h = self.box()
            self.close()
            if w > 2 and h > 2:
                w, h = min(w, self.w - x), min(h, self.h - y)
                self.shell.save_shot(self.pixbuf.new_subpixbuf(x, y, w, h),
                                     self.to_clipboard)
        return True

    def key(self, e):
        if e.keyval == Gdk.KEY_space:
            if self.start:
                self.space = True
            else:
                self.windows = not self.windows
                self.over = self.find() if self.windows else None
                self.pointer_shape("pointer" if self.windows else "crosshair")
                self.queue_draw()
        return True

    def _key_up(self, _w, e):
        if e.keyval == Gdk.KEY_space:
            self.space = False
        return True

    # ---- drawing
    def _draw(self, _w, c):
        px = self.kit.px
        c.set_source_surface(self.shot, 0, 0)
        c.paint()
        if self.windows:
            if self.over:
                rounded(c, *self.over[1], px(10))
                c.set_source_rgba(*hexrgb(self.kit.t.accent), .42)
                c.fill()
            return False
        if self.start:
            x, y, w, h = self.box()
            c.rectangle(x, y, w, h)
            c.set_source_rgba(.5, .5, .5, .28)
            c.fill()
            c.rectangle(x + .5, y + .5, w, h)
            c.set_source_rgba(1, 1, 1, .9)
            c.set_line_width(1)
            c.stroke()
            lines = f"{w}", f"{h}"
        else:
            lines = f"{int(self.at[0])}", f"{int(self.at[1])}"
        for i, t in enumerate(lines):       # size, or position, by the pointer
            x, y = self.at[0] + px(9), self.at[1] + px(14 + 12 * i)
            for dx, dy in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                self.kit.text(c, t, x + dx, y + dy, 10, (1, 1, 1), alpha=.8)
            self.kit.text(c, t, x, y, 10, (0, 0, 0))
        return False
