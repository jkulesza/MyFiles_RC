"""The menu bar: logo, application menus, status icons, Control Center."""
import math
import os
import time

import cairo
from gi.repository import Gdk, Gio, GLib, Gtk

import system
from common import app as app_cmd, hexrgb
from ui import Popup, label, rounded

CMD, OPT, SHIFT, CTRL = "\u2318", "\u2325", "\u21e7", "\u2303"


def logo(c, size, color):
    """A plain apple outline (set general/logo in settings.ini to replace)."""
    c.save()
    c.scale(size, size)
    c.set_source_rgba(*color)
    c.move_to(.50, .32)
    c.curve_to(.40, .27, .16, .22, .10, .48)
    c.curve_to(.06, .72, .24, .99, .37, .98)
    c.curve_to(.43, .975, .45, .945, .50, .945)
    c.curve_to(.55, .945, .57, .975, .63, .98)
    c.curve_to(.76, .99, .94, .72, .90, .48)
    c.curve_to(.84, .22, .60, .27, .50, .32)
    c.fill()
    c.move_to(.49, .25)
    c.curve_to(.47, .10, .58, .00, .70, .00)
    c.curve_to(.72, .14, .62, .25, .49, .25)
    c.fill()
    c.restore()


# ---- status glyphs, each drawn in a unit-height box
def g_wifi(c, h, col, level=3, off=False):
    c.set_line_width(.13 * h)
    c.set_line_cap(cairo.LINE_CAP_BUTT)
    cx, cy = .62 * h, .84 * h
    for i, r in enumerate((.12, .36, .60, .84)):
        c.set_source_rgba(*col, 1 if i <= level and not off else .3)
        if i == 0:
            c.move_to(cx, cy + .06 * h)
            c.arc(cx, cy + .06 * h, .20 * h, -.75 * math.pi, -.25 * math.pi)
            c.close_path()
            c.fill()
        else:
            c.arc(cx, cy + .06 * h, r * h, -.75 * math.pi, -.25 * math.pi)
            c.stroke()
    if off:
        c.set_source_rgba(*col, 1)
        c.set_line_width(.09 * h)
        c.move_to(.22 * h, .12 * h)
        c.line_to(1.02 * h, .95 * h)
        c.stroke()


def g_wired(c, h, col):
    c.set_source_rgba(*col, 1)
    c.set_line_width(.10 * h)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    for x in (.36, .88):
        c.move_to((x - .20) * h, .5 * h)
        c.line_to(x * h if x < .5 else (x - .0) * h, .28 * h)
        c.move_to((x - .20) * h, .5 * h)
        c.line_to(x * h, .72 * h)
        c.stroke()
    c.move_to(.16 * h, .5 * h)
    c.line_to(1.08 * h, .5 * h)
    c.stroke()


def g_battery(c, h, col, pct, charging):
    w, bh, y = 1.62 * h, .80 * h, .10 * h
    c.set_line_width(max(1, .07 * h))
    rounded(c, .04 * h, y, w, bh, .22 * h)
    c.set_source_rgba(*col, .45)
    c.stroke()
    rounded(c, w + .10 * h, y + bh * .33, .09 * h, bh * .34, .04 * h)
    c.fill()
    low = pct <= 10 and not charging
    c.set_source_rgba(*((1, .23, .19) if low else col), 1)
    g = .13 * h
    rounded(c, .04 * h + g, y + g, max(.1 * h, (w - 2 * g) * pct / 100),
            bh - 2 * g, .11 * h)
    c.fill()
    if charging:
        cx = .04 * h + w / 2
        c.move_to(cx + .08 * h, 0)
        c.line_to(cx - .26 * h, .56 * h)
        c.line_to(cx - .02 * h, .56 * h)
        c.line_to(cx - .08 * h, h)
        c.line_to(cx + .26 * h, .44 * h)
        c.line_to(cx + .02 * h, .44 * h)
        c.close_path()
        c.set_source_rgba(1, 1, 1, 1) if sum(col) < 1.5 else \
            c.set_source_rgba(0, 0, 0, 1)
        c.set_line_width(.12 * h)
        c.stroke_preserve()
        c.set_source_rgba(*col, 1)
        c.fill()


def g_search(c, h, col):
    c.set_source_rgba(*col, 1)
    c.set_line_width(.11 * h)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    c.arc(.42 * h, .42 * h, .32 * h, 0, 7)
    c.stroke()
    c.move_to(.66 * h, .66 * h)
    c.line_to(.92 * h, .92 * h)
    c.stroke()


def g_control(c, h, col):
    c.set_line_width(.08 * h)
    for y, on in ((.04, False), (.54, True)):
        rounded(c, .04 * h, y * h + .02 * h, 1.0 * h, .38 * h, .19 * h)
        c.set_source_rgba(*col, 1)
        c.fill_preserve() if on else None
        c.stroke()
        c.arc((.82 if on else .25) * h, (y + .21) * h, .12 * h, 0, 7)
        c.set_source_rgba(*((1, 1, 1) if on and sum(col) < 1.5 else
                            (0, 0, 0) if on else col), 1)
        c.fill()


def g_speaker(c, h, col, level=1.0, muted=False):
    c.set_source_rgba(*col, 1)
    c.move_to(.05 * h, .36 * h)
    c.line_to(.24 * h, .36 * h)
    c.line_to(.48 * h, .14 * h)
    c.line_to(.48 * h, .86 * h)
    c.line_to(.24 * h, .64 * h)
    c.line_to(.05 * h, .64 * h)
    c.close_path()
    c.fill()
    c.set_line_width(.08 * h)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    if muted:
        c.move_to(.62 * h, .38 * h)
        c.line_to(.86 * h, .62 * h)
        c.move_to(.86 * h, .38 * h)
        c.line_to(.62 * h, .62 * h)
        c.stroke()
        return
    for i, r in enumerate((.16, .32, .48)):
        if level > i / 3:
            c.arc(.50 * h, .5 * h, r * h, -.25 * math.pi, .25 * math.pi)
            c.stroke()


def g_sun(c, h, col):
    c.set_source_rgba(*col, 1)
    c.arc(.5 * h, .5 * h, .19 * h, 0, 7)
    c.fill()
    c.set_line_width(.08 * h)
    c.set_line_cap(cairo.LINE_CAP_ROUND)
    for i in range(8):
        a = i * math.pi / 4
        c.move_to(h * (.5 + .31 * math.cos(a)), h * (.5 + .31 * math.sin(a)))
        c.line_to(h * (.5 + .43 * math.cos(a)), h * (.5 + .43 * math.sin(a)))
    c.stroke()


def g_moon(c, h, col):
    """A crescent: one disc with an overlapping disc taken out."""
    c.push_group()
    c.set_source_rgba(*col, 1)
    c.arc(.46 * h, .54 * h, .40 * h, 0, 7)
    c.fill()
    c.set_operator(cairo.OPERATOR_CLEAR)
    c.arc(.66 * h, .34 * h, .34 * h, 0, 7)
    c.fill()
    c.pop_group_to_source()
    c.paint()


def g_bluetooth(c, h, col):
    c.set_source_rgba(*col, 1)
    c.set_line_width(.08 * h)
    c.set_line_join(cairo.LINE_JOIN_ROUND)
    pts = [(.28, .30), (.72, .70), (.50, .92), (.50, .08), (.72, .30),
           (.28, .70)]
    c.move_to(pts[0][0] * h, pts[0][1] * h)
    for x, y in pts[1:]:
        c.line_to(x * h, y * h)
    c.stroke()


class Status(Gtk.EventBox):
    """One clickable item on the right-hand side of the bar."""

    def __init__(self, bar, width, draw, click, tip=None):
        super().__init__()
        self.bar, self.fn = bar, draw
        self.set_visible_window(False)
        self.set_size_request(width, bar.h)
        self.connect("draw", self._draw)
        self.connect("button-press-event", lambda _w, _e: click(self) or True)
        if tip:
            self.set_tooltip_text(tip)

    def _draw(self, _w, c):
        k = self.bar.kit.t.scale
        g = 13 * k
        c.translate(round(8 * k), round((self.bar.h - g) / 2))
        self.fn(c, g, self.bar.kit.fg)
        return False


class Bar(Gtk.Window):
    def __init__(self, shell):
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self.shell, self.kit = shell, shell.kit
        self.h = self.kit.t.bar_h
        m = self.kit.mon
        self.set_title("Menu Bar")
        self.set_type_hint(Gdk.WindowTypeHint.DOCK)
        self.set_accept_focus(False)
        self.set_app_paintable(True)
        self.get_style_context().add_class("shell")
        self.set_size_request(m.width, self.h)
        self.move(m.x, m.y)
        self.connect("draw", self._draw)
        self.app = "?"
        self.net = dict(kind="off", name="", signal=0, radio=False)
        self.bat = None

        box = Gtk.Box()
        self.menubar = Gtk.MenuBar()
        self.menubar.get_style_context().add_class("mac")
        box.pack_start(self.menubar, False, False, self.kit.px(8))
        self.clock = Gtk.Label()
        clk = Gtk.EventBox(visible_window=False)
        clk.add(self.clock)
        clk.connect("button-press-event", lambda *_a: self.calendar() or True)
        box.pack_end(clk, False, False, self.kit.px(12))
        w = self.kit.px
        box.pack_end(Status(self, w(30), g_control,
                            lambda _s: self.control_center(),
                            "Control Center"), False, False, 0)
        box.pack_end(Status(self, w(29), g_search,
                            lambda _s: shell.command("spotlight"),
                            "Spotlight"), False, False, 0)
        self.wifi = Status(self, w(32), self._net_icon, self.net_menu)
        box.pack_end(self.wifi, False, False, 0)
        self.batt = Status(self, w(39), self._bat_icon, self.bat_menu)
        self.batt_text = Gtk.Label()
        box.pack_end(self.batt, False, False, 0)
        box.pack_end(self.batt_text, False, False, 0)
        self.add(box)
        self.set_app(None)
        self.show_all()
        self.tick()
        self.poll()
        GLib.timeout_add_seconds(15, self.poll)

    def _draw(self, _w, c):
        self.kit.paint_wall(c, 0 + self.kit.mon.x, self.kit.mon.y)
        c.set_source_rgba(*self.kit.t.c["bar_tint"])
        c.paint()
        return False

    # ---- status area
    def tick(self):
        fmt = self.shell.cp.get("general", "clock",
                                fallback="%a %b %-d  %-I:%M %p")
        self.clock.set_text(time.strftime(fmt))
        left = 1 if "%S" in fmt else 60 - time.localtime().tm_sec
        GLib.timeout_add(int(left * 1000) + 50, self.tick)
        return False

    def poll(self):
        system.background(lambda: (system.network(), system.battery()),
                          self._polled)
        return True

    def _polled(self, r):
        self.net, self.bat = r
        n = self.net
        self.wifi.set_tooltip_text(n["name"] or
                                   ("Not connected" if n["radio"] else
                                    "Wi-Fi is off"))
        self.batt.set_visible(bool(self.bat))
        self.batt_text.set_visible(bool(self.bat))
        if self.bat:
            self.batt_text.set_text(f"{self.bat[0]}%")
        self.queue_draw()

    def _net_icon(self, c, h, col):
        n = self.net
        if n["kind"] == "wired":
            g_wired(c, h, col)
        else:
            g_wifi(c, h, col, min(3, 1 + n["signal"] // 34)
                   if n["kind"] == "wifi" else -1, not n["radio"])

    def _bat_icon(self, c, h, col):
        if self.bat:
            c.translate(0, h * .06)
            g_battery(c, h * .88, col, self.bat[0], self.bat[1])

    def popup_menu(self, widget, entries):
        m = self.kit.menu(entries)
        m.popup_at_widget(widget, Gdk.Gravity.SOUTH_WEST,
                          Gdk.Gravity.NORTH_WEST, Gtk.get_current_event())
        self._menu = m

    def net_menu(self, w):
        n = self.net
        name = n["name"] or "Not connected"
        self.popup_menu(w, [
            (name, None), None,
            ("Turn Wi-Fi Off" if n["radio"] else "Turn Wi-Fi On",
             lambda: self.set_wifi(not n["radio"])),
            ("Network Settings\u2026",
             lambda: system.spawn("nm-connection-editor"))])

    def set_wifi(self, on):
        system.background(lambda: system.set_wifi(on), lambda _r: self.poll())

    def bat_menu(self, w):
        if self.bat:
            pct, chg, ac = self.bat
            self.popup_menu(w, [
                (f"Battery: {pct}%", None),
                ("Power Source: " + ("Power Adapter" if ac else "Battery"),
                 None), None,
                ("Battery Settings\u2026", lambda: system.spawn(
                    "xfce4-power-manager-settings"))])

    def calendar(self):
        k = self.kit
        w, h, m = k.px(250), k.px(270), k.mon
        p = Popup(k, w, h, m.x + m.width - w - k.px(8), m.y + self.h + k.px(6),
                  k.px(12))
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, margin=k.px(12),
                    spacing=k.px(6))
        b.pack_start(label(time.strftime("%A"), "sub", xalign=0), 0, 0, 0)
        b.pack_start(label(time.strftime("%B %-d, %Y"), "title", xalign=0),
                     False, False, 0)
        b.pack_start(Gtk.Calendar(), True, True, 0)
        p.add(b)
        p.open()

    def control_center(self):
        ControlCenter(self).open()

    # ---- application menus
    def set_app(self, app):
        key = app.key if app else None
        if key == self.app:
            return
        self.app = key
        for ch in self.menubar.get_children():
            self.menubar.remove(ch)
            ch.destroy()
        sh, kit = self.shell, self.kit
        first = Gtk.MenuItem()
        g = kit.px(15)
        img = None
        path = os.path.expanduser(sh.cp.get("general", "logo",
                                            fallback="auto"))
        if path != "auto":
            pb = kit.pixbuf(path, g)
            img = Gtk.Image.new_from_pixbuf(pb) if pb else None
        if not img:
            s = cairo.ImageSurface(cairo.FORMAT_ARGB32, g, g)
            logo(cairo.Context(s), g, (*kit.fg, 1))
            img = Gtk.Image.new_from_surface(s)
        first.add(img)
        first.set_submenu(kit.menu(self.system_menu()))
        self.menubar.append(first)
        name = app.name if app else "Finder"
        finder = not app or app.key == "thunar"
        for i, (title, entries) in enumerate(self.app_menus(app, name,
                                                            finder)):
            it = Gtk.MenuItem(label=title)
            if i == 0:
                it.get_style_context().add_class("app")
            if callable(entries):       # contents depend on open windows
                self.window_item, self.window_entries = it, entries
                entries = entries()
            it.set_submenu(kit.menu(entries))
            self.menubar.append(it)
        self.menubar.show_all()

    def update_windows(self):
        """Refresh the Window menu, unless someone is using the menus."""
        if self.menubar.get_selected_item() is None:
            self.window_item.set_submenu(self.kit.menu(self.window_entries()))

    def focus(self):
        items = self.menubar.get_children()
        if items:
            self.menubar.select_item(items[0])

    def system_menu(self):
        sh = self.shell
        c = sh.command
        recent = []
        for r in sorted(Gtk.RecentManager.get_default().get_items(),
                        key=lambda r: -r.get_modified())[:60]:
            if r.is_local() and r.exists() and len(recent) < 10:
                recent.append((r.get_display_name(), lambda u=r.get_uri():
                               sh.open_uri(u)))
        return [
            ("About This Computer", lambda: c("about")), None,
            ("System Settings\u2026",
             lambda: system.spawn(app_cmd(sh.cp, "settings"))),
            ("App Store\u2026",
             lambda: system.spawn(app_cmd(sh.cp, "store"))), None,
            ("Recent Items", recent or [("None", None)]), None,
            ("Force Quit\u2026", lambda: c("forcequit"), OPT + CMD + "\u238b"),
            None,
            ("Sleep", lambda: c("sleep")),
            ("Restart\u2026", lambda: c("restart")),
            ("Shut Down\u2026", lambda: c("shutdown")), None,
            ("Lock Screen", lambda: c("lock"), CTRL + CMD + "Q"),
            ("Restart FVWM", lambda: sh.fv.send("Restart")),
            (f"Log Out {GLib.get_user_name()}\u2026", lambda: c("logout"),
             SHIFT + CMD + "Q")]

    def app_menus(self, app, name, finder):
        sh = self.shell
        c = sh.command
        key = lambda k: (lambda: sh.type_to_app(k))
        fv = lambda f: (lambda: sh.window_command(f))
        go = lambda p: (lambda: sh.open_path(p))
        have = bool(app)
        opt = lambda f: f if have else None
        yield name, [
            (f"Hide {name}", opt(lambda: c("hide")), CMD + "H"),
            ("Hide Others", opt(lambda: c("hide-others")), OPT + CMD + "H"),
            ("Show All", lambda: c("show-all")), None,
            (f"Quit {name}", opt(lambda: c("quit")), CMD + "Q")]
        if finder and not have:
            yield "File", [
                ("New Finder Window", lambda: system.spawn(
                    app_cmd(sh.cp, "files"))),
                ("New Folder", lambda: c("newfolder"))]
        else:
            yield "File", [
                ("New Window", key("ctrl+n"), CMD + "N"),
                ("New Tab", key("ctrl+t"), CMD + "T"),
                ("Open\u2026", key("ctrl+o"), CMD + "O"), None,
                ("Close", lambda: c("close"), CMD + "W"),
                ("Save", key("ctrl+s"), CMD + "S"),
                ("Save As\u2026", key("ctrl+shift+s"), SHIFT + CMD + "S"),
                None, ("Print\u2026", key("ctrl+p"), CMD + "P")]
        if have:
            yield "Edit", [
                ("Undo", key("ctrl+z"), CMD + "Z"),
                ("Redo", key("ctrl+shift+z"), SHIFT + CMD + "Z"), None,
                ("Cut", key("ctrl+x"), CMD + "X"),
                ("Copy", key("ctrl+c"), CMD + "C"),
                ("Paste", key("ctrl+v"), CMD + "V"),
                ("Select All", key("ctrl+a"), CMD + "A"), None,
                ("Find\u2026", key("ctrl+f"), CMD + "F")]
            yield "View", [
                ("Zoom In", key("ctrl+plus"), CMD + "+"),
                ("Zoom Out", key("ctrl+minus"), CMD + "\u2212"),
                ("Actual Size", key("ctrl+0"), CMD + "0"), None,
                ("Enter or Exit Full Screen", lambda: c("fullscreen"),
                 CTRL + CMD + "F")]
        if finder:
            home = GLib.get_home_dir()
            D = GLib.UserDirectory
            d = lambda k: GLib.get_user_special_dir(k) or home
            yield "Go", [
                ("Documents", go(d(D.DIRECTORY_DOCUMENTS))),
                ("Desktop", go(d(D.DIRECTORY_DESKTOP))),
                ("Downloads", go(d(D.DIRECTORY_DOWNLOAD))),
                ("Home", go(home)), ("Computer", go("/")),
                ("Applications", lambda: c("launchpad")), None,
                ("Trash", lambda: sh.open_uri("trash:///"))]

        def windows():
            out = [
                ("Minimize", opt(fv("MacMinimize")), CMD + "M"),
                ("Zoom", opt(fv("MacZoom"))),
                ("Fill", opt(fv("MacTile 100 100 0 0")), CTRL + CMD + "\u2191"),
                ("Center", opt(fv("MacCenter")), CTRL + CMD + "C"),
                ("Move & Resize", [
                    ("Left", opt(fv("MacTile 50 100 0 0")),
                     CTRL + CMD + "\u2190"),
                    ("Right", opt(fv("MacTile 50 100 50 0")),
                     CTRL + CMD + "\u2192"),
                    ("Top", opt(fv("MacTile 100 50 0 0"))),
                    ("Bottom", opt(fv("MacTile 100 50 0 50"))), None,
                    ("Top Left", opt(fv("MacTile 50 50 0 0"))),
                    ("Top Right", opt(fv("MacTile 50 50 50 0"))),
                    ("Bottom Left", opt(fv("MacTile 50 50 0 50"))),
                    ("Bottom Right", opt(fv("MacTile 50 50 50 50")))]),
                ("Move to Space", [
                    (f"Desktop {i + 1}", opt(fv(f"MacMoveToSpace {i}")))
                    for i in range(4)]), None,
                ("Mission Control", lambda: c("mission"), CTRL + "\u2191")]
            if app and app.windows:
                out.append(None)
                for w in app.windows[:20]:
                    mark = "\u2713 " if w.is_active() else "    "
                    title = w.get_name()
                    out.append((mark + (title if len(title) < 60 else
                                        title[:57] + "\u2026"),
                                lambda w=w: sh.activate(w)))
            return out
        yield "Window", windows
        yield "Help", [
            ("Keyboard Shortcuts", lambda: sh.open_path(
                os.path.join(sh.root, "README.md"))),
            ("FVWM Manual", lambda: system.spawn(
                app_cmd(sh.cp, "terminal") + " -e 'man fvwm3all'"))]


class ControlCenter(Popup):
    """Wi-Fi, Bluetooth, appearance, brightness and sound."""

    def __init__(self, bar):
        k = bar.kit
        self.bar = bar
        w, h, m = k.px(300), k.px(262), k.mon
        super().__init__(k, w, h, m.x + m.width - w - k.px(8),
                         m.y + bar.h + k.px(6), k.px(14),
                         tint=(*hexrgb(k.t.c["window"]), .72))
        self.bt = None
        self.vol, self.bri = (0, False), system.brightness()
        self.drag = None
        self.connect("motion-notify-event", self._motion)
        self.connect("button-release-event", self._release)
        system.background(lambda: (system.bluetooth(), system.volume()),
                          self._loaded)

    def _loaded(self, r):
        self.bt, self.vol = r[0], r[1] or (0, True)
        if self.alive:
            self.queue_draw()

    def card(self, c, x, y, w, h):
        k = self.kit
        rounded(c, x, y, w, h, k.px(11))
        c.set_source_rgba(*hexrgb(k.t.c["card"]), .62)
        c.fill()

    def toggle(self, c, x, y, on, glyph, title, sub, width):
        k, px = self.kit, self.px
        r = px(14)
        c.arc(x + r, y + r, r, 0, 7)
        if on:
            c.set_source_rgb(*hexrgb(k.t.accent))
        else:
            c.set_source_rgba(*k.fg, .13)
        c.fill()
        c.save()
        g = px(15)
        c.translate(x + r - g / 2, y + r - g / 2)
        glyph(c, g, (1, 1, 1) if on else k.fg)
        c.restore()
        k.text(c, title, x + 2 * r + px(8), y + r - (px(7) if sub else 0), 13,
               weight=600)
        if sub:
            k.text(c, sub, x + 2 * r + px(8), y + r + px(8), 11,
                   hexrgb(k.t.c["subtle"]), width=width - 2 * r - px(12))

    @property
    def px(self):
        return self.kit.px

    def paint(self, c):
        px, k = self.px, self.kit
        m = px(12)
        half = (self.w - 3 * m) // 2
        self.card(c, m, m, half, px(96))
        n = self.bar.net

        def wifi(c, h, col):
            c.translate(-.10 * h, 0)
            g_wifi(c, h * .95, col)
        self.toggle(c, m + px(10), m + px(12), n["radio"], wifi, "Wi-Fi",
                    (n["name"] if n["kind"] == "wifi" else "On") if n["radio"]
                    else "Off", half - px(14))
        self.toggle(c, m + px(10), m + px(54), bool(self.bt), g_bluetooth,
                    "Bluetooth", "Not available" if self.bt is None else
                    "On" if self.bt else "Off", half - px(14))
        x2 = 2 * m + half
        self.card(c, x2, m, half, px(44))
        self.toggle(c, x2 + px(10), m + px(8), k.t.dark, g_moon, "Dark Mode",
                    "", half)
        self.card(c, x2, m + px(52), half, px(44))
        self.toggle(c, x2 + px(10), m + px(60), False, g_search, "Mission",
                    "", half)
        self.slider(c, 0, "Display", g_sun, self.bri)
        self.slider(c, 1, "Sound", lambda c, h, col: g_speaker(
            c, h, col, self.vol[0], self.vol[1]), self.vol[0])

    def track(self, i):
        px, m = self.px, self.px(12)
        y = m + px(104) + i * px(70)
        return m + px(12), y + px(28), self.w - 2 * m - px(24), px(22), y

    def slider(self, c, i, title, glyph, value):
        px, k = self.px, self.kit
        x, ty, w, h, y = self.track(i)
        self.card(c, px(12), y, self.w - 2 * px(12), px(62))
        k.text(c, title, x, y + px(15), 13, weight=600)
        rounded(c, x, ty, w, h, h / 2)
        c.set_source_rgba(*k.fg, .13)
        c.fill()
        if value is not None:
            kx = x + h / 2 + (w - h) * value
            rounded(c, x, ty, kx - x + h / 2, h, h / 2)
            c.set_source_rgb(1, 1, 1)
            c.fill()
            c.arc(kx, ty + h / 2, h / 2 - .5, 0, 7)
            c.set_source_rgb(1, 1, 1)
            c.fill_preserve()
            c.set_source_rgba(0, 0, 0, .22)
            c.set_line_width(1)
            c.stroke()
        c.save()
        g = px(13)
        c.translate(x + px(6), ty + (h - g) / 2)
        glyph(c, g, (.42, .42, .45))
        c.restore()

    def click(self, x, y, _e):
        px, m = self.px, self.px(12)
        half = (self.w - 3 * m) // 2
        if m <= y < m + px(96):
            if x < m + half:
                if y < m + px(48):
                    n = self.bar.net
                    n["radio"] = not n["radio"]
                    if not n["radio"]:
                        n["kind"] = "off"
                    self.bar.set_wifi(n["radio"])
                elif self.bt is not None:
                    self.bt = not self.bt
                    system.background(lambda v=self.bt:
                                      system.set_bluetooth(v))
            else:
                self.close()
                self.bar.shell.command("appearance" if y < m + px(48)
                                       else "mission")
                return True
            self.queue_draw()
            return True
        for i in (0, 1):
            tx, ty, w, h, _y = self.track(i)
            if ty - px(6) <= y <= ty + h + px(6):
                self.drag = i
                self._slide(x)
        return True

    def _slide(self, x):
        tx, _ty, w, h, _y = self.track(self.drag)
        v = max(0, min(1, (x - tx - h / 2) / (w - h)))
        if self.drag == 0 and self.bri is not None:
            self.bri = v
            system.set_brightness(v)
        elif self.drag == 1:
            self.vol = (v, False)
            system.set_volume(v)
        self.queue_draw()

    def _motion(self, _w, e):
        if self.drag is not None:
            self._slide(e.x_root - self.x)
        return True

    def _release(self, _w, _e):
        self.drag = None
        return True
