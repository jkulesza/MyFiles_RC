"""The Dock: magnification, running dots, minimised windows and the Trash."""
import math
import os
import time

import cairo
from gi.repository import Gdk, Gio, GLib, Gtk

import system
from apps import launch
from common import app as app_cmd, save_state
from ui import region, rounded


class Item:
    def __init__(self, kind, key, name, info=None, win=None):
        self.kind, self.key, self.name = kind, key, name
        self.info, self.win = info, win
        self.app = None
        self.bounce = 0         # time a launch bounce started
        self.x = self.w = 0
        self.size = 0
        self.dx = self.dy = 0   # distance still to slide into place
        self.pin = None         # its entry in the "pinned" setting


class Dock(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell, self.kit = shell, shell.kit
        cp, px = shell.cp, self.kit.px
        self.base = px(cp.getint("dock", "size", fallback=48))
        big = px(cp.getint("dock", "magnified_size", fallback=76))
        self.max = max(self.base, big) if cp.getboolean(
            "dock", "magnification", fallback=True) else self.base
        self.autohide = cp.getboolean("dock", "autohide", fallback=False)
        self.pad, self.gap, self.edge = px(5), px(3), px(4)
        self.pill_h = self.base + 2 * self.pad + px(2)
        self.h = max(self.max + px(52), self.base * 2)
        m = self.kit.mon
        self.w = m.width
        self.items, self.mouse, self.hover = [], None, None
        self.zoom, self.slide = 0.0, 1.0 if self.autohide else 0.0
        self.anim, self.menu_open = 0, False
        self.set_title("Dock")
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_accept_focus(False)
        self.set_app_paintable(True)
        self.get_style_context().add_class("shell")
        self.set_size_request(self.w, self.h)
        self.move(m.x, m.y + m.height - self.h)
        self.top = m.y + m.height - self.h
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.LEAVE_NOTIFY_MASK
                        | Gdk.EventMask.ENTER_NOTIFY_MASK
                        | Gdk.EventMask.BUTTON_PRESS_MASK
                        | Gdk.EventMask.BUTTON_RELEASE_MASK)
        self.connect("draw", self._draw)
        self.connect("motion-notify-event", self._motion)
        self.connect("leave-notify-event", self._leave)
        self.connect("button-press-event", self._press)
        self.connect("button-release-event", self._release)
        self.trash = Gio.File.new_for_uri("trash:///")
        self.trash_full = False
        self.pressed = None
        self.origin = self.pointer = (0, 0)
        self.drag = None            # the icon being dragged
        self.home = []              # the order before the drag
        self.grip = (0, 0)          # where it was grabbed, as a fraction
        self.stale = False          # contents changed during the drag
        self.connect("grab-broken-event", lambda *_a: self.drop(False))
        self.connect("unmap", lambda *_a: self.drop(False))
        self.rebuild()
        self.realize()
        self.reshape()
        self.show_all()
        self.check_trash()
        GLib.timeout_add_seconds(5, self.check_trash)

    # ---- contents
    def pinned(self):
        return [p.strip() for p in self.shell.cp.get(
            "dock", "pinned", fallback="").split(",") if p.strip()]

    def downloads(self):
        """The Downloads folder, if it is wanted here and exists."""
        d = GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DOWNLOAD)
        if (self.shell.cp.getboolean("dock", "downloads", fallback=True)
                and d and os.path.isdir(d) and d != GLib.get_home_dir()):
            return d
        return None

    def rebuild(self):
        if self.drag:
            self.stale = True
            return
        apps, old = self.shell.apps, {(i.kind, i.key): i for i in self.items}
        out, seen = [], set()

        def add(kind, key, name, info=None, win=None, app=None,
                pin=None):
            it = old.get((kind, key)) or Item(kind, key, name, info, win)
            it.app, it.name, it.win, it.pin = app, name, win, pin
            if app and it.bounce and app.windows:
                it.bounce = 0
            out.append(it)
        for p in self.pinned():
            if p == "launchpad":
                add("launchpad", p, "Launchpad", pin=p)
                continue
            if p == "settings":
                add("settings", p, "System Settings", pin=p)
                continue
            info = apps.find(p)
            if not info:
                continue
            key = (info.get_id() or p).removesuffix(".desktop").lower()
            if key in seen:
                continue
            seen.add(key)
            run = apps.running.get(key)
            from apps import RENAME
            add("app", key, RENAME.get(key, info.get_name()), info, app=run,
                pin=p)
        for key, a in apps.running.items():
            if key not in seen:
                add("app", key, a.name, a.info, app=a)
        add("sep", "sep", "")
        if self.downloads():
            add("downloads", "downloads", "Downloads")
        for a in apps.running.values():
            for w in a.windows:
                if self.shell.minimized(w) and w.get_xid() not in apps.hidden:
                    add("window", w.get_xid(), w.get_name(), a.info, w, a)
        add("trash", "trash", "Trash")
        self.items = out
        self.wake()

    def check_trash(self):
        def count():
            try:
                i = self.trash.query_info("trash::item-count", 0, None)
                return i.get_attribute_uint32("trash::item-count") > 0
            except GLib.Error:
                d = os.path.join(GLib.get_user_data_dir(), "Trash", "files")
                return os.path.isdir(d) and bool(os.listdir(d))

        def done(full):
            if full != self.trash_full:
                self.trash_full = full
                self.queue_draw()
        system.background(count, done)
        return True

    # ---- geometry
    def layout(self):
        """Position icons so the point under the pointer stays put."""
        rest = [self.kit.px(13) if i.kind == "sep" else self.base + 2 * self.gap
                for i in self.items]
        total = sum(rest)
        left = (self.w - total) / 2
        mx = self.mouse
        amount = self.zoom * (self.max / self.base - 1)
        reach = 2.6 * (self.base + 2 * self.gap)
        x, sizes = left, []
        for it, w in zip(self.items, rest):
            k = 1.0
            if amount and mx is not None and it.kind != "sep":
                d = abs(mx - (x + w / 2))
                if d < reach:
                    k += amount * math.cos(math.pi * d / (2 * reach)) ** 2
            sizes.append(k)
            x += w
        grown = [w if it.kind == "sep"
                 else self.base * k + 2 * self.gap
                 for it, w, k in zip(self.items, rest, sizes)]
        start = left - (sum(grown) - total) / 2
        if amount and mx is not None:
            pos, gpos = left, 0
            for i, (w, g) in enumerate(zip(rest, grown)):
                if mx < pos + w or i == len(rest) - 1:
                    gpos += g * max(0, min(1, (mx - pos) / w))
                    break
                pos += w
                gpos += g
            start = mx - gpos if left <= mx <= left + total else (
                left if mx < left else left + total - sum(grown))
        x = start
        for it, g, k in zip(self.items, grown, sizes):
            it.x, it.w, it.size = x, g, self.base * k
            x += g
        return start - self.pad, x - start + 2 * self.pad

    def offset(self):
        return self.slide * (self.pill_h + self.edge + self.kit.px(2))

    def icon_y(self, it):
        lift = 0
        if it.bounce:
            t = time.monotonic() - it.bounce
            lift = abs(math.sin(t * math.pi / .62)) * self.base * .55
        bottom = self.h - self.edge - self.pad - self.kit.px(2)
        y = bottom - it.size - lift + self.offset()
        if it is self.drag:
            return max(self.kit.px(40), min(y, self.pointer[1] - self.grip[1] * it.size))
        return y + it.dy

    def icon_x(self, it):
        if it is self.drag:
            return self.pointer[0] - self.grip[0] * it.size
        return it.x + self.gap + it.dx

    # ---- painting
    def paint(self, c, mask=False):
        px, t = self.kit.px, self.kit.t
        x, w = self.layout()
        y = self.h - self.edge - self.pill_h + self.offset()
        r = px(17)
        rounded(c, x, y, w, self.pill_h, r)
        if mask:
            c.fill()
        else:
            c.save()
            c.clip_preserve()
            self.kit.paint_wall(c, self.kit.mon.x, self.top)
            c.set_source_rgba(*t.c["dock_tint"])
            c.paint()
            c.restore()
            c.new_path()
            rounded(c, x + 1, y + 1, w - 2, self.pill_h - 2, r - 1)
            c.set_source_rgba(*t.c["rim"])
            c.set_line_width(1)
            c.stroke()
            rounded(c, x + .5, y + .5, w - 1, self.pill_h - 1, r)
            c.set_source_rgba(*t.c["edge"])
            c.stroke()
        # The dragged icon goes last, on top of the others.
        for it in sorted(self.items, key=lambda i: i is self.drag):
            if it.kind == "sep":
                if not mask:
                    c.set_source_rgba(*self.kit.fg, .28)
                    c.rectangle(round(it.x + it.w / 2), y + px(9), 1,
                                self.pill_h - px(18))
                    c.fill()
                continue
            ix, iy, s = self.icon_x(it), self.icon_y(it), it.size
            img = self.surface(it, s)
            c.save()
            c.translate(*((round(ix), round(iy)) if s == self.base
                          else (ix, iy)))
            k = s / img.get_width()
            c.scale(k, k)
            c.set_source_surface(img, 0, 0)
            c.get_source().set_filter(cairo.FILTER_GOOD)
            c.paint()
            if self.pressed is it and not self.drag and not mask:
                c.set_source_rgba(0, 0, 0, .3)
                c.mask_surface(img, 0, 0)
            c.restore()
            if (it.app and it.kind == "app" and it is not self.drag
                    and not mask):
                c.arc(it.x + it.w / 2 + it.dx, self.h - self.edge - px(3.4)
                      + self.offset(), px(1.8), 0, 7)
                c.set_source_rgba(*self.kit.fg, .75)
                c.fill()
        if self.drag:
            if self.away() and self.removable(self.drag):
                self.bubble(c, self.drag, mask, "Remove")
        elif self.hover and self.hover.name and not self.menu_open:
            self.bubble(c, self.hover, mask, self.hover.name)
        if mask and self.autohide:
            c.rectangle(0, self.h - 2, self.w, 2)
            c.fill()

    def bubble(self, c, it, mask, text):
        px = self.kit.px
        lay = self.kit.layout(c, text, 13)
        tw = min(lay.get_pixel_size()[0], px(320))
        w, h = tw + px(22), px(25)
        cx = self.icon_x(it) + it.size / 2
        x = max(2, min(self.w - w - 2, cx - w / 2))
        y = self.icon_y(it) - h - px(12)
        rounded(c, x, y, w, h, px(6))
        c.move_to(cx - px(6), y + h - 1)
        c.line_to(cx, y + h + px(6))
        c.line_to(cx + px(6), y + h - 1)
        c.close_path()
        col = (.18, .18, .20) if self.kit.t.dark else (.94, .94, .95)
        c.set_source_rgb(*col)
        c.fill()
        if not mask:
            self.kit.text(c, text, x + w / 2, y + h / 2, 13, align=.5,
                          width=px(320))

    def surface(self, it, size):
        """Icon art at rest size, or at full zoom to be scaled down."""
        s = self.base if size == self.base else self.max
        k = self.kit
        if it.kind == "launchpad":
            return k.tile("launchpad", s)
        if it.kind == "settings":
            return k.tile("settings", s)
        if it.kind == "downloads":
            return k.tile("downloads", s)
        if it.kind == "trash":
            return k.tile("trashfull" if self.trash_full else "trash", s)
        if it.kind == "window":
            return self.window_tile(it, s)
        return k.tile_for(it.key, it.info.get_icon() if it.info else None, s,
                          it.app.windows[0] if it.app and it.app.windows
                          else None)

    def window_tile(self, it, s):
        """A miniature window with its program's icon in the corner."""
        ck = ("min", it.app.key, s)
        cached = self.kit._cache.get(ck)
        if cached:
            return cached
        out = cairo.ImageSurface(cairo.FORMAT_ARGB32, s, s)
        c = cairo.Context(out)
        u = s / 100
        rounded(c, 6 * u, 18 * u, 88 * u, 64 * u, 6 * u)
        c.set_source_rgb(*((.16, .16, .17) if self.kit.t.dark
                           else (.98, .98, .98)))
        c.fill_preserve()
        c.save()
        c.clip()
        c.rectangle(0, 18 * u, s, 12 * u)
        c.set_source_rgb(*((.25, .25, .26) if self.kit.t.dark
                           else (.90, .90, .91)))
        c.fill()
        c.restore()
        for i, col in enumerate(((1, .37, .34), (1, .74, .18),
                                 (.16, .78, .25))):
            c.arc((13 + 8 * i) * u, 24 * u, 2.6 * u, 0, 7)
            c.set_source_rgb(*col)
            c.fill()
        rounded(c, 6 * u, 18 * u, 88 * u, 64 * u, 6 * u)
        c.set_source_rgba(0, 0, 0, .3)
        c.set_line_width(1)
        c.stroke()
        badge = self.kit.app_tile(it.app, round(44 * u))
        c.set_source_surface(badge, 54 * u, 52 * u)
        c.paint()
        out.flush()
        self.kit._cache[ck] = out
        return out

    def _draw(self, _w, c):
        self.kit.paint_wall(c, self.kit.mon.x, self.top, blur=False)
        self.paint(c)
        return False

    def reshape(self):
        gw = self.get_window()
        if gw:
            gw.shape_combine_region(
                region(self.w, self.h, lambda c: self.paint(c, True)), 0, 0)

    # ---- animation: runs only while something is moving
    def wake(self):
        if not self.anim:
            self.last = time.monotonic()
            self.anim = GLib.timeout_add(14, self._frame)

    def _frame(self):
        now = time.monotonic()
        dt, self.last = min(.05, now - self.last), now
        over = self.mouse is not None or self.menu_open
        want = 1.0 if (self.mouse is not None and not self.menu_open
                       and not self.drag) else 0.0
        hide = 1.0 if self.autohide and not over else 0.0
        self.zoom = self._toward(self.zoom, want, dt / .13)
        self.slide = self._toward(self.slide, hide, dt / .20)
        bouncing = sliding = False
        for it in self.items:
            if it.dx or it.dy:
                k = math.exp(-dt / .06)
                it.dx = it.dx * k if abs(it.dx) > .5 else 0
                it.dy = it.dy * k if abs(it.dy) > .5 else 0
                sliding = True
            if it.bounce:
                if now - it.bounce > 8 * .62:       # gave up waiting
                    it.bounce = 0
                else:
                    bouncing = True
        self.reshape()
        self.queue_draw()
        if self.zoom == want and self.slide == hide and not (
                bouncing or sliding):
            self.anim = 0
            if not want:
                self.hover = None
                self.reshape()
            return False
        return True

    @staticmethod
    def _toward(v, target, step):
        return min(target, v + step) if v < target else max(target, v - step)

    # ---- pointer
    def at(self, x):
        for it in self.items:
            if it.x <= x < it.x + it.w and it.kind != "sep":
                return it
        return None

    def _motion(self, _w, e):
        self.pointer = (e.x, e.y)
        if self.pressed and e.state & Gdk.ModifierType.BUTTON1_MASK:
            if not self.drag and math.dist(
                    self.pointer, self.origin) > self.kit.px(5):
                self.lift(self.pressed)
            if self.drag:
                self.mouse, self.hover = e.x, None
                self.arrange()
                self.wake()
                return True
        elif self.drag:             # the release went astray
            self.drop(False)
        self.mouse = e.x
        self.hover = self.at(e.x)
        self.wake()
        return True

    def _leave(self, _w, e):
        if e.mode == Gdk.CrossingMode.NORMAL and not self.drag:
            self.mouse = None
            self.hover = None
            self.wake()
        return True

    def _press(self, _w, e):
        it = self.at(e.x)
        if not it:
            return True
        if e.button == 1 and not e.state & Gdk.ModifierType.CONTROL_MASK:
            self.pressed, self.origin = it, (e.x, e.y)
            self.queue_draw()
        elif self.pressed:
            pass
        elif e.button == 3 or e.button == 1:
            self.context(it, e)
        elif e.button == 2 and it.info:
            launch(it.info)
        return True

    def _release(self, _w, e):
        if e.button != 1:
            return True
        if self.drag:
            self.pointer = (e.x, e.y)
            self.drop(True)
            return True
        it, self.pressed = self.pressed, None
        self.queue_draw()
        if it and self.at(e.x) is it:
            self.click(it, e)
        return True

    # ---- dragging icons to rearrange them
    def lift(self, it):
        if it.kind not in ("app", "launchpad", "settings", "downloads") or (
                it.kind == "app" and not (it.pin or it.info)):
            return
        x, y = self.origin
        self.grip = tuple(max(0, min(1, v / it.size)) for v in (
            x - self.icon_x(it), y - self.icon_y(it)))
        self.home = list(self.items)
        self.drag = it

    def away(self):
        """Dragged clear of the Dock?"""
        return self.pointer[1] < self.h - self.edge - 2 * self.pill_h

    @staticmethod
    def removable(it):
        return bool(it.pin) or it.kind == "downloads"

    def arrange(self):
        """Put the dragged icon in the slot under the pointer."""
        it = self.drag
        others = [i for i in self.home if i is not it]
        pins = sum(bool(i.pin) for i in others)
        home = self.home.index(it)
        slot = self.base + 2 * self.gap
        rest = sum(self.kit.px(13) if i.kind == "sep" else slot
                   for i in self.items)
        to = max(0, int((self.pointer[0] - (self.w - rest) / 2) // slot))
        if self.away() or it.kind == "downloads":
            to = home
        elif to > pins:     # open programs that are not kept stay at the end
            to = pins if it.pin else home
        order = others[:to] + [it] + others[to:]
        if order != self.items:
            self.settle(order)

    def settle(self, order):
        """Change the order, letting each icon slide to its new place."""
        self.layout()
        was = {i: i.x for i in self.items}
        self.items = order
        self.layout()
        for i in order:
            if i in was and i is not self.drag:
                i.dx += was[i] - i.x

    def drop(self, keep):
        it, self.pressed = self.drag, None
        if not it:
            return False
        if keep:
            self.arrange()
        else:
            self.settle(self.home)
        x, y = self.icon_x(it), self.icon_y(it)
        self.drag = None
        it.dx = it.dy = 0
        it.dx, it.dy = x - self.icon_x(it), y - self.icon_y(it)
        if keep and self.away() and self.removable(it):
            self.remove(it)
        elif self.items != self.home:
            self.keep_order(it)
        elif self.stale:
            self.rebuild()
        self.home, self.stale = [], False
        px, py = self.pointer
        inside = keep and 0 <= px < self.w and (
            self.h - self.edge - self.pill_h <= py < self.h)
        self.mouse = px if inside and self.at(px) else None
        self.hover = self.at(px) if inside else None
        self.wake()
        return False

    def remove(self, it):
        """Take an icon off; an open program stays until it is closed."""
        self.layout()
        was = {i: i.x for i in self.items}
        if it.kind == "downloads":
            self.show_downloads(False)
        else:
            self.pin(it.pin, False)
        self.layout()
        for i in self.items:
            if i in was and i is not it:
                i.dx += was[i] - i.x

    def show_downloads(self, on):
        value = "yes" if on else "no"
        self.shell.cp.set("dock", "downloads", value)
        save_state("dock", "downloads", value)
        self.rebuild()

    def keep_order(self, it):
        """Save the new order.  Pinned programs not installed are left in."""
        ident = it.pin or it.key
        pins = [p for p in self.pinned() if p != ident]
        n = self.items.index(it)
        after = next((i.pin for i in self.items[n + 1:] if i.pin), None)
        before = next((i.pin for i in self.items[:n][::-1] if i.pin), None)
        if after:
            pins.insert(pins.index(after), ident)
        elif before:
            pins.insert(pins.index(before) + 1, ident)
        else:
            pins.append(ident)
        self.save_pins(pins)

    def click(self, it, e=None):
        sh = self.shell
        if it.kind == "downloads":
            self.context(it, e)
        elif it.kind == "launchpad":
            sh.command("launchpad")
        elif it.kind == "settings":
            system.spawn(app_cmd(sh.cp, "settings"))
        elif it.kind == "trash":
            sh.open_uri("trash:///")
        elif it.kind == "window":
            sh.activate(it.win)
        elif it.app and it.app.windows:
            sh.activate_app(it.app)
        elif it.info:
            it.bounce = time.monotonic()
            self.wake()
            launch(it.info)

    def recent_downloads(self, folder):
        found = []
        try:
            for f in os.scandir(folder):
                if not f.name.startswith(".") and not f.name.endswith(
                        (".part", ".crdownload")):
                    found.append((f.stat(follow_symlinks=False).st_mtime,
                                  f.name, f.path))
        except OSError:
            pass
        return sorted(found, reverse=True)[:12]

    # ---- right-click menu
    def context(self, it, e):
        sh, entries = self.shell, []
        if it.kind == "trash":
            entries = [("Open", lambda: sh.open_uri("trash:///")), None,
                       ("Empty Trash", (lambda: sh.command("emptytrash"))
                        if self.trash_full else None)]
        elif it.kind == "downloads":
            folder = self.downloads()
            if not folder:
                self.rebuild()
                return
            for _t, n, path in self.recent_downloads(folder):
                entries.append((n[:47] + "\u2026" if len(n) > 48 else n,
                                lambda path=path: sh.open_path(path)))
            entries += [None] if entries else []
            entries += [("Open in Finder", lambda: sh.open_path(folder)),
                        ("Remove from Dock",
                         lambda: self.show_downloads(False))]
        elif it.kind == "window":
            entries = [("Open", lambda: sh.activate(it.win)),
                       ("Close", lambda: it.win.close(sh.now()))]
        elif it.kind in ("launchpad", "settings"):
            entries = [("Open", lambda: self.click(it)),
                       ("Remove from Dock", lambda: self.pin(it.pin, False))]
        else:
            a = it.app
            if a:
                for w in a.windows[:15]:
                    n = w.get_name()
                    mark = ("\u2713 " if w.is_active() else
                            "\u25c6 " if sh.minimized(w) else "    ")
                    entries.append((mark + (n[:47] + "\u2026" if len(n) > 48
                                            else n),
                                    lambda w=w: sh.activate(w)))
                entries.append(None)
            if it.info:
                entries.append(("New Window" if a else "Open",
                                lambda: launch(it.info)))
                for act in it.info.list_actions()[:6]:
                    entries.append((it.info.get_action_name(act),
                                    lambda act=act: it.info.launch_action(
                                        act, None)))
                pins = [p.lower() for p in self.pinned()]
                ident = next((p for p in self.pinned() if (
                    lambda f: f and (f.get_id() or "").removesuffix(".desktop")
                    .lower() == it.key)(sh.apps.find(p))), None)
                entries.append(("Remove from Dock" if ident
                                else "Keep in Dock",
                                lambda: self.pin(ident or it.key, not ident)))
            if a:
                entries += [None,
                            ("Show All Windows", lambda: sh.command(
                                "expose " + a.key)),
                            ("Hide", lambda: sh.hide(a)),
                            ("Quit", lambda: sh.quit(a))]
        if it.kind == "trash":          # ways to bring back what was removed
            entries.append(None)
            for p, n in (("launchpad", "Launchpad"),
                         ("settings", "System Settings")):
                if p not in self.pinned():
                    entries.append((f"Add {n} to Dock",
                                    lambda p=p: self.pin(p, True)))
            if not self.downloads():
                entries.append(("Add Downloads to Dock",
                                lambda: self.show_downloads(True)))
            if entries[-1] is None:
                entries.pop()
        entries += [None, ("Turn Hiding Off" if self.autohide
                           else "Turn Hiding On",
                           lambda: sh.command("dock-autohide"))]
        m = self.kit.menu(entries)
        self.menu_open, self.hover = True, None
        self.wake()

        def done(_m):
            self.menu_open = False
            _d, x, y = self.shell.pointer()
            if y < self.kit.mon.y + self.kit.mon.height - self.pill_h:
                self.mouse = None
            self.wake()
        m.connect("deactivate", done)
        self._menu = m
        rect = Gdk.Rectangle()
        rect.x, rect.width = int(it.x), int(it.w)
        rect.y, rect.height = (self.h - self.edge - self.pill_h
                               - self.kit.px(6)), self.pill_h
        m.popup_at_rect(self.get_window(), rect, Gdk.Gravity.NORTH,
                        Gdk.Gravity.SOUTH, e)

    def pin(self, ident, on):
        pins = self.pinned()
        if on:
            pins.append(ident)
        else:
            pins = [p for p in pins if p != ident]
        self.save_pins(pins)

    def save_pins(self, pins):
        value = ", ".join(pins)
        self.shell.cp.set("dock", "pinned", value)
        save_state("dock", "pinned", value)
        self.rebuild()

    def set_autohide(self, on):
        self.autohide = on
        self.wake()
