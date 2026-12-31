"""App switcher, Spotlight, Launchpad, Mission Control and the volume HUD."""
import math
import os
import re
import time
import urllib.parse

import cairo
from gi.repository import Gdk, GLib, Gtk

import bar as glyphs
from apps import RENAME, launch
from calc import calculate, convert
from common import app as app_cmd, hexrgb
from files import FileSearch
from system import spawn
from ui import Popup, rounded

MODS = (Gdk.ModifierType.MOD4_MASK | Gdk.ModifierType.SUPER_MASK
        | Gdk.ModifierType.MOD1_MASK)


class Switcher(Popup):
    """Cmd+Tab: one icon per program, most recent first."""

    def __init__(self, shell, step):
        self.shell = shell
        k = shell.kit
        self.apps = [shell.apps.running[a] for a in shell.apps.recent
                     if a in shell.apps.running]
        self.sel = step % max(1, len(self.apps))
        m, n = k.mon, len(self.apps)
        self.cell = min(k.px(112), (m.width - k.px(80)) // max(1, n))
        self.pad = k.px(16)
        w, h = n * self.cell + 2 * self.pad, self.cell + k.px(44)
        super().__init__(k, w, h, m.x + (m.width - w) // 2,
                         m.y + (m.height - h) // 2, k.px(18),
                         tint=(*hexrgb(k.t.c["window"]), .62))
        self.connect("motion-notify-event", self._motion)
        GLib.timeout_add(20, self._watch)

    def _watch(self):
        """Letting go of Cmd (or Option) chooses the highlighted program."""
        if not self.alive:
            return False
        if not self.shell.modifiers() & MODS:
            self.choose()
            return False
        return True

    def step(self, n):
        self.sel = (self.sel + n) % max(1, len(self.apps))
        self.queue_draw()

    def choose(self):
        app = self.apps[self.sel] if self.apps else None
        self.close()
        if app and app.windows:
            self.shell.activate_app(app)

    def paint(self, c):
        px, k = self.kit.px, self.kit
        for i, a in enumerate(self.apps):
            x = self.pad + i * self.cell
            if i == self.sel:
                rounded(c, x, self.pad - px(4), self.cell, self.cell, px(12))
                c.set_source_rgba(*k.fg, .16)
                c.fill()
                k.text(c, a.name, x + self.cell / 2, self.h - px(17), 13,
                       align=.5, width=self.cell * 1.6)
            s = self.cell - px(16)
            c.set_source_surface(k.app_tile(a, s), x + px(8),
                                 self.pad + px(4))
            c.paint()

    def index(self, x):
        i = int((x - self.pad) // self.cell)
        return i if 0 <= i < len(self.apps) else None

    def _motion(self, _w, e):
        i = self.index(e.x_root - self.x)
        if i is not None and i != self.sel:
            self.sel = i
            self.queue_draw()
        return True

    def click(self, x, _y, _e):
        i = self.index(x)
        if i is not None:
            self.sel = i
            self.choose()
        return True

    def key(self, e):
        kv = Gdk.keyval_to_lower(e.keyval)
        if kv == Gdk.KEY_ISO_Left_Tab or kv in (Gdk.KEY_Left, Gdk.KEY_grave):
            self.step(-1)
        elif kv == Gdk.KEY_Tab:
            self.step(-1 if e.state & Gdk.ModifierType.SHIFT_MASK else 1)
        elif kv == Gdk.KEY_Right:
            self.step(1)
        elif kv == Gdk.KEY_Return:
            self.choose()
        elif kv in (Gdk.KEY_q, Gdk.KEY_h) and self.apps:
            a = self.apps.pop(self.sel)
            (self.shell.quit if kv == Gdk.KEY_q else self.shell.hide)(a)
            if not self.apps:
                self.close()
            else:
                self.sel %= len(self.apps)
                self.queue_draw()
        return True


def app_list(apps):
    seen = {}
    for info in apps.by_id.values():
        if info.should_show():
            key = (info.get_id() or "").removesuffix(".desktop").lower()
            seen.setdefault(info.get_name(), (key, info))
    out = [(RENAME.get(k, n), k, i) for n, (k, i) in seen.items()]
    return sorted(out, key=lambda a: a[0].lower())


def match(q, name, info):
    """Lower is better; None means no match."""
    n = name.lower()
    if n.startswith(q):
        return 0
    if any(w.startswith(q) for w in re.split(r"[\s\-_.]+", n)):
        return 1
    if q in n:
        return 2
    words = " ".join([info.get_name() or "", info.get_generic_name() or "",
                      info.get_executable() or "",
                      *(info.get_keywords() or [])]).lower()
    return 3 if len(q) > 1 and q in words else None


class TextPopup(Popup):
    """A popup that edits one line of text itself."""
    text = ""

    def edit(self, e):
        ctrl = e.state & (Gdk.ModifierType.CONTROL_MASK
                          | Gdk.ModifierType.MOD4_MASK)
        if e.keyval == Gdk.KEY_BackSpace:
            self.text = "" if ctrl else self.text[:-1]
        elif ctrl:
            if Gdk.keyval_to_lower(e.keyval) != Gdk.KEY_v:
                return False
            t = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text()
            self.text += (t or "").split("\n")[0][:200]
        else:
            u = Gdk.keyval_to_unicode(e.keyval)
            if not u or u < 32 or u == 127:
                return False
            self.text += chr(u)
        self.changed()
        return True


class Spotlight(TextPopup):
    def __init__(self, shell):
        self.shell = shell
        k, m = shell.kit, shell.kit.mon
        self.row, self.head = k.px(40), k.px(54)
        self.results, self.sel = [], 0
        self.all = app_list(shell.apps)
        self.files, self.search = [], FileSearch(self.found)
        self.on_close = self.search.stop
        w = k.px(620)
        super().__init__(k, w, self.head, m.x + (m.width - w) // 2,
                         m.y + m.height // 5, k.px(12),
                         tint=(*hexrgb(k.t.c["window"]), .86))

    def changed(self):
        q = self.text.strip()
        self.files = []
        if len(q) > 1 and q[0] not in "~/":
            self.search.start(q)
        else:
            self.search.stop()
        self.sel = 0
        self.fill()

    def found(self, paths):
        """File names arrive a moment later; keep the same row highlighted."""
        if self.alive:
            old = self.results[self.sel][:3] if self.results else None
            self.files = paths
            self.fill()
            rows = [r[:3] for r in self.results]
            self.sel = rows.index(old) if self.sel and old in rows else 0
            self.queue_draw()

    def file_row(self, path):
        home = os.path.expanduser("~")
        where = os.path.dirname(path)
        where = "~" + where[len(home):] if where.startswith(home) else where
        folder = os.path.isdir(path)
        return (os.path.basename(path), where, "finder" if folder else "file",
                None, lambda: self.shell.open_path(path), path)

    def fill(self):
        q = self.text.strip()
        ql = q.lower()
        res = []
        if q:
            answer = convert(q)
            kind = "Conversion" if answer else "Calculator"
            answer = answer or calculate(q)
            if answer:
                res.append(("= " + answer, kind, "calc", None,
                            lambda: self.copy(answer)))
            hits = []
            for name, key, info in self.all:
                r = match(ql, name, info)
                if r is not None:
                    hits.append((r, len(name), name, key, info))
            for r, _n, name, key, info in sorted(hits, key=lambda h: h[:3])[:5]:
                res.append((name, "Application", key, info,
                            lambda i=info: launch(i)))
            recent = []
            if len(ql) > 1:
                for r in Gtk.RecentManager.get_default().get_items():
                    path = r.is_local() and r.get_uri_display()
                    if path and ql in os.path.basename(path).lower() \
                            and r.exists():
                        recent.append(path)
            paths = list(dict.fromkeys(recent[:2] + self.files))
            res += map(self.file_row, paths[:4 if hits else 7])
            path = os.path.expanduser(q)
            if q[0] in "~/" and os.path.exists(path):
                res.insert(0, (q, "Open", "finder", None,
                               lambda: self.shell.open_path(path), path))
            res.append((f"Search the web for \u201c{q}\u201d", "Web", "web",
                        None, lambda: spawn(
                            app_cmd(self.shell.cp, "browser")
                            + " 'https://duckduckgo.com/?q="
                            + urllib.parse.quote_plus(q) + "'")))
        self.results = res
        self.h = self.head + (len(self.results) * self.row
                              + self.kit.px(10) if self.results else 0)
        self.set_size_request(self.w, self.h)
        gw = self.get_window()
        gw.move_resize(self.x, self.y, self.w, self.h)
        from ui import shape_window
        shape_window(gw, self.w, self.h, self.radius)
        self.queue_draw()

    def copy(self, text):
        self.shell.copy(text.replace(",", ""))

    def paint(self, c):
        k, px = self.kit, self.kit.px
        c.save()
        g = px(20)
        c.translate(px(17), (self.head - g) / 2)
        glyphs.g_search(c, g, hexrgb(k.t.c["subtle"]))
        c.restore()
        x = px(50)
        if self.text:
            w = k.text(c, self.text, x, self.head / 2, 22, weight=300,
                       width=self.w - x - px(20))
        else:
            k.text(c, "Spotlight Search", x, self.head / 2, 22,
                   hexrgb(k.t.c["subtle"]), 300, alpha=.7)
            w = 0
        c.set_source_rgb(*hexrgb(k.t.accent))
        c.rectangle(x + w + 1, px(14), px(1.5), self.head - px(28))
        c.fill()
        if self.results:
            c.set_source_rgba(*k.fg, .14)
            c.rectangle(0, self.head, self.w, 1)
            c.fill()
        for i, (name, kind, key, info, *_a) in enumerate(self.results):
            y = self.head + px(5) + i * self.row
            col, sub = k.fg, hexrgb(k.t.c["subtle"])
            if i == self.sel:
                rounded(c, px(7), y, self.w - px(14), self.row, px(7))
                c.set_source_rgb(*hexrgb(k.t.accent))
                c.fill()
                col = sub = (1, 1, 1)
            s = px(28)
            icon = (k.tile_for(key, info.get_icon(), s) if info else
                    k.tile("finder", s) if key == "finder" else
                    k.tile("s:" + key, s, {
                        "calc": "accessories-calculator",
                        "web": "web-browser",
                        "file": "text-x-generic"}.get(key)))
            c.set_source_surface(icon, px(15), y + (self.row - s) // 2)
            c.paint()
            k.text(c, name, px(53), y + self.row / 2, 14, col,
                   width=self.w - px(250 if _a[1:] else 180))
            k.text(c, kind, self.w - px(19), y + self.row / 2, 12, sub,
                   align=1, width=px(170))

    def go(self, i, reveal=False):
        """Open a result; with Cmd held, show a file in its folder instead."""
        if 0 <= i < len(self.results):
            row = self.results[i]
            self.close()
            if reveal and row[5:]:
                self.shell.reveal(row[5])
            else:
                row[4]()

    def click(self, _x, y, _e):
        if y > self.head:
            self.go(int((y - self.head - self.kit.px(5)) // self.row))
        return True

    def key(self, e):
        n = max(1, len(self.results))
        if e.keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
            self.sel = (self.sel + 1) % n
        elif e.keyval in (Gdk.KEY_Up, Gdk.KEY_ISO_Left_Tab):
            self.sel = (self.sel - 1) % n
        elif e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.go(self.sel, e.state & Gdk.ModifierType.MOD4_MASK)
            return True
        elif e.keyval == Gdk.KEY_space and \
                e.state & Gdk.ModifierType.MOD4_MASK:
            self.close()
            return True
        else:
            return self.edit(e)
        self.queue_draw()
        return True


class Launchpad(TextPopup):
    COLS, ROWS = 7, 5

    def __init__(self, shell):
        self.shell = shell
        k, m = shell.kit, shell.kit.mon
        self.all = app_list(shell.apps)
        self.shown = self.all
        self.page, self.sel = 0, None
        super().__init__(k, m.width, m.height, m.x, m.y,
                         tint=(.05, .05, .09, .38))
        self.connect("scroll-event", self._scroll)
        self.shift = 0          # pages still to slide, or dragged by a swipe
        self.swipe = 0          # how far the current swipe has gone
        self.turned = False     # one page for each swipe
        self.quiet = self.anim = 0

    def changed(self):
        self.shift = 0
        q = self.text.strip().lower()
        if q:
            hits = [(match(q, n, i), n, k, i) for n, k, i in self.all]
            self.shown = [h[1:] for h in sorted(
                (h for h in hits if h[0] is not None), key=lambda h: h[:2])]
        else:
            self.shown = self.all
        self.page, self.sel = 0, 0 if q else None
        self.queue_draw()

    @property
    def pages(self):
        return max(1, math.ceil(len(self.shown) / (self.COLS * self.ROWS)))

    def grid(self):
        px = self.kit.px
        mx, top = self.w * .10, px(92)
        cw = (self.w - 2 * mx) / self.COLS
        ch = (self.h - top - px(74)) / self.ROWS
        return mx, top, cw, ch, round(min(ch * .60, cw * .55, px(92)))

    def paint(self, c):
        k, px, white = self.kit, self.kit.px, (1, 1, 1)
        w, h, y = px(230), px(28), px(36)
        x = (self.w - w) / 2
        rounded(c, x, y, w, h, px(7))
        c.set_source_rgba(1, 1, 1, .16)
        c.fill_preserve()
        c.set_source_rgba(1, 1, 1, .25)
        c.set_line_width(1)
        c.stroke()
        c.save()
        g = px(12)
        c.translate(x + px(9), y + (h - g) / 2)
        glyphs.g_search(c, g, (.9, .9, .92))
        c.restore()
        k.text(c, self.text or "Search", x + px(28), y + h / 2, 13, white,
               alpha=1 if self.text else .6, width=w - px(40))
        for page in range(self.pages):
            at = page - self.page + self.shift
            if -1 < at < 1:
                c.save()
                c.translate(round(at * self.w), 0)
                self.paint_page(c, page)
                c.restore()
        if self.pages > 1:
            for i in range(self.pages):
                c.arc(self.w / 2 + (i - (self.pages - 1) / 2) * px(17),
                      self.h - px(40), px(3.5), 0, 7)
                c.set_source_rgba(1, 1, 1, .95 if i == self.page else .4)
                c.fill()

    def paint_page(self, c, page):
        k, px, white = self.kit, self.kit.px, (1, 1, 1)
        mx, top, cw, ch, s = self.grid()
        n = self.COLS * self.ROWS
        for i, (name, key, info) in enumerate(
                self.shown[page * n:(page + 1) * n]):
            cx = mx + (i % self.COLS + .5) * cw
            cy = top + (i // self.COLS) * ch
            if self.sel == i and page == self.page:
                rounded(c, cx - cw * .42, cy, cw * .84, ch * .96, px(12))
                c.set_source_rgba(1, 1, 1, .16)
                c.fill()
            c.set_source_surface(k.tile_for(key, info.get_icon(), s),
                                 round(cx - s / 2), round(cy + ch * .06))
            c.paint()
            k.text(c, name, cx, cy + ch * .06 + s + px(15), 13, white,
                   align=.5, width=cw * .9)

    def turn(self, n):
        """Slide to another page."""
        page = max(0, min(self.pages - 1, self.page + n))
        self.shift += page - self.page
        self.page = page
        self.slide()

    def slide(self):
        if not self.anim:
            self.last = time.monotonic()
            self.anim = GLib.timeout_add(14, self._frame)

    def _frame(self):
        now = time.monotonic()
        self.shift *= math.exp(-(now - self.last) / .07)
        self.last = now
        if abs(self.shift) < .001 or not self.alive:
            self.shift = self.anim = 0
        if self.alive:
            self.queue_draw()
        return bool(self.anim)

    def _scroll(self, _w, e):
        """A two-finger swipe drags the page along, then turns it."""
        way = Gdk.ScrollDirection
        if e.direction == way.SMOOTH:
            step = e.delta_x if abs(e.delta_x) > abs(e.delta_y) else e.delta_y
        else:
            step = -1 if e.direction in (way.UP, way.LEFT) else 1
        if self.quiet:
            GLib.source_remove(self.quiet)
        self.quiet = GLib.timeout_add(150, self._swiped)
        if self.turned or not step:
            return True
        self.swipe += step
        if abs(self.swipe) >= 1:        # one notch of a mouse wheel
            self.turned = True
            self.turn(1 if self.swipe > 0 else -1)
        elif not self.anim:
            end = self.page + (1 if self.swipe > 0 else -1)
            give = .15 if 0 <= end < self.pages else .04
            self.shift = -self.swipe * give
            self.queue_draw()
        return True

    def _swiped(self):
        """The fingers have stopped."""
        self.quiet = self.swipe = 0
        self.turned = False
        if self.alive and self.shift:
            self.slide()
        return False

    def open_index(self, i):
        i += self.page * self.COLS * self.ROWS
        if 0 <= i < len(self.shown):
            info = self.shown[i][2]
            self.close()
            launch(info)

    def click(self, x, y, _e):
        mx, top, cw, ch, _s = self.grid()
        px = self.kit.px
        if y > self.h - px(60) and self.pages > 1:
            i = round((x - self.w / 2) / px(17) + (self.pages - 1) / 2)
            if 0 <= i < self.pages:
                self.page = i
                self.queue_draw()
                return True
        col, row = int((x - mx) // cw), int((y - top) // ch)
        i = row * self.COLS + col
        n = len(self.shown) - self.page * self.COLS * self.ROWS
        if 0 <= col < self.COLS and 0 <= row < self.ROWS and i < n:
            self.open_index(i)
        elif y > px(80):
            self.close()
        return True

    def key(self, e):
        move = {Gdk.KEY_Left: -1, Gdk.KEY_Right: 1, Gdk.KEY_Up: -self.COLS,
                Gdk.KEY_Down: self.COLS}.get(e.keyval)
        if move:
            n = self.COLS * self.ROWS
            i = self.page * n + (self.sel if self.sel is not None else -move)
            i = max(0, min(len(self.shown) - 1, i + move))
            self.page, self.sel = divmod(i, n)
            self.queue_draw()
        elif e.keyval in (Gdk.KEY_Page_Up, Gdk.KEY_Page_Down):
            self.turn(1 if e.keyval == Gdk.KEY_Page_Down else -1)
        elif e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.open_index(self.sel or 0)
        elif e.keyval == Gdk.KEY_F4:
            self.close()
        else:
            return self.edit(e)
        return True


class Mission(Popup):
    """Mission Control, or App Expose when given a single program."""

    def __init__(self, shell, app=None):
        self.shell, self.app = shell, app
        k, m = shell.kit, shell.kit.mon
        super().__init__(k, m.width, m.height, m.x, m.y,
                         tint=(.05, .05, .09, .30))
        self.strip = 0 if app else k.px(118)
        self.cards, self.hover = [], None
        self.start, self.leaving = None, None
        self.space = shell.space()
        self.desks = shell.spaces.all()
        for w in shell.stacked():
            if app and w not in app.windows:
                continue
            shot = shell.shots.get(w.get_xid())
            x, y, ww, hh = w.get_client_window_geometry()
            if shot:
                x, y, ww, hh = shot[1]
            a = shell.apps.app_for(w)
            self.cards.append(dict(win=w, app=a, at=(x - m.x, y - m.y, ww, hh),
                                   img=shot[0] if shot else None))
        self.arrange()
        self.connect("motion-notify-event", self._motion)

    @staticmethod
    def space_height(kit):
        return kit.px(118) - kit.px(40)

    def arrange(self):
        """Choose the row count that shows the windows largest."""
        px, n = self.kit.px, len(self.cards)
        if not n:
            return
        top = self.strip + px(34)
        aw, ah = self.w - px(80), self.h - top - px(40)
        gap, cap = px(34), px(26)
        order = sorted(self.cards, key=lambda d: (d["at"][1] // (self.h // 2),
                                                  d["at"][0]))
        best = None
        for rows in range(1, n + 1):
            per = math.ceil(n / rows)
            lines = [order[i:i + per] for i in range(0, n, per)]
            k = min([1.0] + [(aw - gap * (len(r) - 1))
                             / sum(d["at"][2] for d in r) for r in lines]
                    + [(ah - (gap + cap) * (len(lines) - 1) - cap)
                       / sum(max(d["at"][3] for d in r) for r in lines)])
            if best is None or k > best[0]:
                best = (k, lines)
        k, lines = max(.02, best[0]), best[1]
        th = sum(max(d["at"][3] for d in r) * k for r in lines) \
            + (gap + cap) * (len(lines) - 1)
        y = top + max(0, (ah - cap - th) / 2)
        for r in lines:
            rh = max(d["at"][3] for d in r) * k
            x = (self.w - sum(d["at"][2] for d in r) * k
                 - gap * (len(r) - 1)) / 2
            for d in r:
                w, h = d["at"][2] * k, d["at"][3] * k
                d["to"] = (x, y + (rh - h) / 2, w, h)
                x += w + gap
            y += rh + gap + cap

    def open(self):
        self.start = time.monotonic()
        super().open()
        GLib.timeout_add(14, self._frame)
        return self

    def progress(self):
        t = min(1, (time.monotonic() - self.start) / .22)
        return 1 - (1 - t) ** 3

    def _frame(self):
        if not self.alive:
            return False
        self.queue_draw()
        return self.progress() < 1

    def spaces(self):
        px = self.kit.px
        h = self.space_height(self.kit)
        w = h * self.w / self.h
        gap, n = px(18), len(self.desks)
        k = min(1, (self.w - gap * (n + 1)) / (n * w))      # many Spaces
        w, h = w * k, h * k
        x = (self.w - n * w - (n - 1) * gap) / 2
        return [(d, x + i * (w + gap), px(12), w, h)
                for i, d in enumerate(self.desks)]

    def space_name(self, number):
        win = self.shell.spaces.window(number)
        return self.shell.apps.app_for(win).name if win else "Desktop"

    def paint(self, c):
        k, px, p = self.kit, self.kit.px, self.progress()
        if self.strip:
            c.set_source_rgba(1, 1, 1, .10 * p)
            c.rectangle(0, 0, self.w, self.strip)
            c.fill()
            for i, x, y, w, h in self.spaces():
                y -= (1 - p) * self.strip
                self.space_thumb(c, i, x, y, w, h)
                k.text(c, self.space_name(i), x + w / 2, y + h + px(13), 12,
                       (1, 1, 1), align=.5, width=w)
        if not self.cards:
            k.text(c, "No Open Windows", self.w / 2, self.h / 2, 20,
                   (1, 1, 1), 300, .5, alpha=.8)
        for d in reversed(self.cards):          # topmost window last
            x, y, w, h = (a + (b - a) * p for a, b in zip(d["at"], d["to"]))
            r = px(10) * w / d["at"][2]
            for s in range(5):
                rounded(c, x - s * 1.5, y + s, w + 3 * s, h + s, r + s)
                c.set_source_rgba(0, 0, 0, .07)
                c.fill()
            c.save()
            rounded(c, x, y, w, h, r)
            c.clip()
            if d["img"]:
                c.translate(x, y)
                c.scale(w / d["img"].get_width(), h / d["img"].get_height())
                c.set_source_surface(d["img"], 0, 0)
                c.get_source().set_filter(cairo.FILTER_BILINEAR)
                c.paint()
            else:
                c.set_source_rgb(*hexrgb(k.t.c["window"]))
                c.paint()
                s = round(min(px(96), h * .5, w * .5))
                if s > 8:
                    c.set_source_surface(k.app_tile(d["app"], s),
                                         x + (w - s) / 2, y + (h - s) / 2)
                    c.paint()
            c.restore()
            if d is self.hover:
                rounded(c, x - px(3), y - px(3), w + px(6), h + px(6),
                        r + px(3))
                c.set_source_rgb(*hexrgb(k.t.accent))
                c.set_line_width(px(3))
                c.stroke()
        if self.hover and p == 1:
            d = self.hover
            x, y, w, h = d["to"]
            name = d["win"].get_name()
            tw = min(k.layout(c, name, 13).get_pixel_size()[0], px(420))
            cy = min(self.h - px(16), y + h + px(19))
            rounded(c, x + w / 2 - tw / 2 - px(10), cy - px(12), tw + px(20),
                    px(24), px(6))
            c.set_source_rgba(.1, .1, .12, .78)
            c.fill()
            k.text(c, name, x + w / 2, cy, 13, (1, 1, 1), align=.5,
                   width=px(420))

    def space_thumb(self, c, i, x, y, w, h):
        k, px = self.kit, self.kit.px
        c.save()
        rounded(c, x, y, w, h, px(5))
        c.clip()
        s = w / self.w
        c.save()
        c.translate(x, y)
        c.scale(w / k.wall.get_width(), h / k.wall.get_height())
        c.set_source_surface(k.wall, 0, 0)
        c.get_source().set_filter(cairo.FILTER_FAST)
        c.paint()
        c.restore()
        for win in reversed(self.shell.stacked(i)):     # topmost window last
            pic = self.shell.thumbs.get(win)
            gx, gy, gw, gh = pic[1] if pic else win.get_client_window_geometry()
            gx, gy = x + (gx - k.mon.x) * s, y + (gy - k.mon.y) * s
            gw, gh = max(1, gw * s), max(1, gh * s)
            c.save()
            rounded(c, gx, gy, gw, gh, 2)
            c.clip()
            if pic:
                c.translate(gx, gy)
                c.scale(gw / pic[0].get_width(), gh / pic[0].get_height())
                c.set_source_surface(pic[0], 0, 0)
                c.paint()
            else:           # not seen since the shell started
                c.set_source_rgb(*hexrgb(k.t.c["window"]))
                c.paint()
                t = round(min(px(28), gw * .6, gh * .6))
                if t > 5:
                    c.set_source_surface(
                        k.app_tile(self.shell.apps.app_for(win), t),
                        gx + (gw - t) / 2, gy + (gh - t) / 2)
                    c.paint()
            c.restore()
            rounded(c, gx, gy, gw, gh, 2)
            c.set_source_rgba(0, 0, 0, .3)
            c.set_line_width(.7)
            c.stroke()
        c.restore()
        if i == self.space:
            rounded(c, x - px(2), y - px(2), w + px(4), h + px(4), px(7))
            c.set_source_rgb(1, 1, 1)
            c.set_line_width(px(2))
            c.stroke()

    def hit(self, x, y):
        for d in self.cards:
            dx, dy, w, h = d["to"]
            if dx <= x < dx + w and dy <= y < dy + h:
                return d
        return None

    def _motion(self, _w, e):
        d = self.hit(e.x_root - self.x, e.y_root - self.y)
        if d is not self.hover:
            self.hover = d
            self.queue_draw()
        return True

    def click(self, x, y, _e):
        if self.strip and y < self.strip:
            for i, sx, _sy, w, _h in self.spaces():
                if sx <= x < sx + w:
                    self.close()
                    self.shell.spaces.go(i)
                    return True
        d = self.hit(x, y)
        self.close()
        if d:
            self.shell.activate(d["win"])
        return True

    def key(self, e):
        if e.keyval in (Gdk.KEY_Up, Gdk.KEY_Down, Gdk.KEY_F3,
                        Gdk.KEY_Return):
            self.close()
        elif e.keyval in (Gdk.KEY_Left, Gdk.KEY_Right) \
                and e.state & Gdk.ModifierType.CONTROL_MASK:
            step = 1 if e.keyval == Gdk.KEY_Right else -1
            self.close()
            self.shell.spaces.step(step)
        return True


class Hud(Popup):
    """The square volume/brightness bezel."""
    one = None

    def __init__(self, kit):
        s, m = kit.px(200), kit.mon
        super().__init__(kit, s, s, m.x + (m.width - s) // 2,
                         m.y + m.height - s - kit.px(140), kit.px(18),
                         grab=False, tint=(*hexrgb(kit.t.c["window"]), .66))
        self.timer = 0

    @classmethod
    def show_level(cls, kit, kind, level, muted=False):
        if not cls.one or not cls.one.alive:
            cls.one = cls(kit).open()
        h = cls.one
        h.kind, h.level, h.muted = kind, level, muted
        h.queue_draw()
        if h.timer:
            GLib.source_remove(h.timer)
        h.timer = GLib.timeout_add(1300, h._expire)

    def _expire(self):
        self.timer = 0
        self.close()
        return False

    def paint(self, c):
        px, k = self.kit.px, self.kit
        g = px(84)
        c.save()
        c.translate((self.w - g) / 2, px(38))
        col = hexrgb(k.t.c["subtle"])
        if self.kind == "volume":
            glyphs.g_speaker(c, g, col, self.level, self.muted)
        else:
            glyphs.g_sun(c, g, col)
        c.restore()
        n, w = 16, (self.w - px(40)) / 16
        lit = 0 if self.muted else round(self.level * n)
        for i in range(n):
            c.rectangle(px(20) + i * w + 1, self.h - px(28), w - 2, px(8))
            c.set_source_rgba(*k.fg, .75 if i < lit else .14)
            c.fill()
