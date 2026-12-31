"""Small pictures of windows, for the desktops along the top of Mission Control.

A window on another desktop is not drawn anywhere, so its picture has to be
taken while it can still be seen.  The scaling happens in the X server, which
keeps this cheap enough to repeat every few seconds.
"""
import math

import cairo
from gi.repository import Gdk, GdkX11, GLib

EVERY = 3000        # ms between pictures


def foreign(disp, xid):
    """Another program's window, for copying.

    GDK remembers its size from the first time, so ask to hear of changes.
    """
    gw = GdkX11.X11Window.foreign_new_for_display(disp, xid)
    if gw:
        gw.set_events(gw.get_events() | Gdk.EventMask.STRUCTURE_MASK)
    return gw


class Thumbs:
    def __init__(self, shell, height):
        """height: how tall a whole desktop is drawn, in pixels."""
        self.shell, self.scale = shell, height / shell.kit.mon.height
        self.pics, self.timer = {}, 0
        GLib.timeout_add(EVERY, self._tick)

    def soon(self):
        """After a change of window or desktop, once things have been drawn."""
        if not self.timer:
            self.timer = GLib.timeout_add(350, self._soon)

    def _soon(self):
        self.timer = 0
        self.leaving()
        return False

    def leaving(self):
        """One picture of what is in view, full screen or not."""
        if not self.shell.busy():
            self.look()

    def _tick(self):
        sh = self.shell
        # Full screen usually means video or a game: leave those in peace.
        if sh.dock.get_visible() and not sh.busy():
            self.look()
        return True

    def look(self):
        # Without a compositor, covered windows have no contents to copy.
        whole = Gdk.Screen.get_default().is_composited()
        top = self.shell.stacked()
        self.take(top if whole else top[:1])

    def take(self, wins):
        for w in wins:
            pic = self._picture(w)
            if pic:
                self.pics[w.get_xid()] = pic

    def forget(self, win):
        self.pics.pop(win.get_xid(), None)

    def get(self, win):
        """(surface, (x, y, width, height)) or None."""
        pic = self.pics.get(win.get_xid())
        if not pic:
            return None
        now = win.get_client_window_geometry()
        return pic[0], tuple(a + b for a, b in zip(now, pic[1]))

    def _picture(self, win):
        sh, out = self.shell, None
        xid = win.get_xid()
        frame = sh.keys.frame_of(xid)
        Gdk.error_trap_push()
        try:
            gw = foreign(sh.disp, frame)
            if gw and gw.is_visible():
                _o, x, y = gw.get_origin()
                w, h = gw.get_width(), gw.get_height()
                out = self._shrink(gw, w, h), tuple(
                    a - b for a, b in zip((x, y, w, h),
                                          win.get_client_window_geometry()))
        except (TypeError, cairo.Error):
            out = None
        return None if Gdk.error_trap_pop() else out

    def _shrink(self, gw, w, h):
        """Halve repeatedly, which averages the pixels, then fit exactly."""
        tw = max(1, math.ceil(w * self.scale))
        th = max(1, math.ceil(h * self.scale))
        src = None
        while True:
            nw, nh = max(tw, (w + 1) // 2), max(th, (h + 1) // 2)
            if nw < 2 * tw and nh < 2 * th:
                nw, nh = tw, th
            dst = gw.create_similar_surface(cairo.CONTENT_COLOR, nw, nh)
            c = cairo.Context(dst)
            c.scale(nw / w, nh / h)
            if src is None:
                Gdk.cairo_set_source_window(c, gw, 0, 0)
            else:
                c.set_source_surface(src, 0, 0)
            c.get_source().set_filter(cairo.FILTER_BILINEAR)
            c.get_source().set_extend(cairo.EXTEND_PAD)
            c.paint()
            src, w, h = dst, nw, nh
            if (nw, nh) == (tw, th):
                return src
