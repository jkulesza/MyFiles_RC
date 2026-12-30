"""Drawing helpers and pop-up windows used by the menu bar, Dock and overlays."""
import math
import os
import time

import cairo
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, PangoCairo

from common import CACHE, hexrgb


def rounded(c, x, y, w, h, r):
    r = max(0, min(r, w / 2, h / 2))
    c.new_sub_path()
    c.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    c.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    c.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    c.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    c.close_path()


def squircle(c, x, y, s):
    """The continuous-corner tile shape of app icons."""
    n, a = 5.0, s / 2
    for i in range(73):
        t = i * math.pi / 36
        ct, st = math.cos(t), math.sin(t)
        px = x + a + a * math.copysign(abs(ct) ** (2 / n), ct)
        py = y + a + a * math.copysign(abs(st) ** (2 / n), st)
        (c.move_to if i == 0 else c.line_to)(px, py)
    c.close_path()


class Kit:
    """Theme-aware fonts, icons and wallpaper surfaces."""

    def __init__(self, theme, monitor):
        self.t, self.mon = theme, monitor
        self.px = theme.px
        self.fg = hexrgb(theme.c["text"])
        self.icons = Gtk.IconTheme.get_default()
        self.load_walls()
        self._cache = {}
        self.install_css()

    def load_walls(self):
        self.wall, self.blur = self._wall("wallpaper"), self._wall("blur")

    def _wall(self, name):
        folder = os.environ.get("MAC_ASSETS", "")
        try:
            return cairo.ImageSurface.create_from_png(
                os.path.join(folder, name + ".png"))
        except (cairo.Error, OSError, MemoryError):
            s = cairo.ImageSurface(cairo.FORMAT_RGB24, 64, 64)
            c = cairo.Context(s)
            c.set_source_rgb(.35, .5, .8)
            c.paint()
            return s

    def paint_wall(self, c, x, y, blur=True):
        """Paint the wallpaper as seen by a window at screen position x, y."""
        c.set_source_surface(self.blur if blur else self.wall,
                             self.mon.x - x, self.mon.y - y)
        c.get_source().set_extend(cairo.EXTEND_PAD)
        c.paint()

    # ---- text
    def layout(self, c, text, size, weight=400, width=None):
        lay = PangoCairo.create_layout(c)
        fd = Pango.FontDescription()
        fd.set_family(self.t.font)
        fd.set_weight(weight)
        fd.set_absolute_size(self.t.scale * size * Pango.SCALE)
        lay.set_font_description(fd)
        lay.set_text(text, -1)
        if width:
            lay.set_width(int(width * Pango.SCALE))
            lay.set_ellipsize(Pango.EllipsizeMode.MIDDLE)
        return lay

    def text(self, c, text, x, y, size, color=None, weight=400, align=0,
             width=None, alpha=1):
        """Draw vertically centred on y; align 0 left, .5 centre, 1 right."""
        lay = self.layout(c, text, size, weight, width)
        ink, log = lay.get_pixel_extents()
        w, h = log.width, log.height
        if width and align:
            lay.set_width(-1 if w <= width else int(width * Pango.SCALE))
        c.set_source_rgba(*(color or self.fg), alpha)
        c.move_to(round(x - w * align - log.x), round(y - h / 2))
        PangoCairo.show_layout(c, lay)
        c.new_path()
        return w

    # ---- icons
    def pixbuf(self, gicon, size):
        info = None
        if isinstance(gicon, str):
            info = self.icons.lookup_icon(gicon, size,
                                          Gtk.IconLookupFlags.FORCE_SIZE)
            if not info and os.path.isabs(gicon):
                gicon = Gio.FileIcon.new(Gio.File.new_for_path(gicon))
        if gicon and not isinstance(gicon, str) and not info:
            info = self.icons.lookup_by_gicon(gicon, size,
                                              Gtk.IconLookupFlags.FORCE_SIZE)
        try:
            return info.load_icon() if info else None
        except GLib.Error:
            return None

    def tile(self, key, size, gicon=None, pixbuf=None):
        """An app icon as a cairo surface: a rounded tile holding the art."""
        ck = (key, size, time.strftime("%j") if key == "calendar" else "")
        if ck in self._cache:
            return self._cache[ck]
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        c = cairo.Context(s)
        special = getattr(self, "_tile_" + key, None)
        m = size * .06
        c.translate(m, m)
        b = size - 2 * m
        if special:
            special(c, b)
        else:
            self._tile_base(c, b, "#ffffff", "#e9e9ec")
            art = round(b * .74)
            pb = self.pixbuf(gicon, art) if gicon else None
            pb = pb or pixbuf or self.pixbuf("application-x-executable", art)
            if pb:
                k = art / max(pb.get_width(), pb.get_height())
                c.save()
                c.translate((b - pb.get_width() * k) / 2,
                            (b - pb.get_height() * k) / 2)
                c.scale(k, k)
                Gdk.cairo_set_source_pixbuf(c, pb, 0, 0)
                c.paint()
                c.restore()
        s.flush()
        self._cache[ck] = s
        return s

    def _tile_base(self, c, b, top, bottom):
        for i in range(3):                      # soft contact shadow
            squircle(c, -.4 * i, .01 * b + .6 * i, b + .8 * i)
            c.set_source_rgba(0, 0, 0, .07)
            c.fill()
        g = cairo.LinearGradient(0, 0, 0, b)
        g.add_color_stop_rgb(0, *hexrgb(top))
        g.add_color_stop_rgb(1, *hexrgb(bottom))
        squircle(c, 0, 0, b)
        c.set_source(g)
        c.fill()

    def _tile_finder(self, c, b):
        self._tile_base(c, b, "#4fb4fb", "#1673e6")
        x, y, w, h = .19 * b, .27 * b, .62 * b, .47 * b
        rounded(c, x, y, w * .45, h * .4, .05 * b)
        c.set_source_rgb(.80, .91, 1)
        c.fill()
        rounded(c, x, y + .07 * b, w, h - .07 * b, .06 * b)
        g = cairo.LinearGradient(0, y, 0, y + h)
        g.add_color_stop_rgb(0, 1, 1, 1)
        g.add_color_stop_rgb(1, .86, .94, 1)
        c.set_source(g)
        c.fill()
        c.set_source_rgba(.09, .42, .86, .9)    # a friendly folder
        c.set_line_width(.035 * b)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        for ex in (.40, .60):
            c.move_to(ex * b, .46 * b)
            c.line_to(ex * b, .52 * b)
        c.stroke()
        c.arc(.5 * b, .50 * b, .14 * b, .22 * math.pi, .78 * math.pi)
        c.stroke()

    def _tile_launchpad(self, c, b):
        self._tile_base(c, b, "#e8eaef", "#b9bec9")
        cols = ["#ff5f57", "#febc2e", "#34c759", "#0a84ff", "#af52de",
                "#ff9f0a", "#5ac8fa", "#ff375f", "#8e8e93"]
        q = .17 * b
        for i, col in enumerate(cols):
            rounded(c, b * (.2 + .215 * (i % 3)), b * (.2 + .215 * (i // 3)),
                    q, q, q * .28)
            c.set_source_rgb(*hexrgb(col))
            c.fill()

    def _tile_settings(self, c, b):
        self._tile_base(c, b, "#dcdde1", "#9a9ca3")
        c.translate(b / 2, b / 2)
        c.set_source_rgb(.30, .31, .34)
        for i in range(24):
            c.save()
            c.rotate(i * math.pi / 12)
            c.rectangle(-.018 * b, -.39 * b, .036 * b, .07 * b)
            c.fill()
            c.restore()
        c.set_line_width(.055 * b)
        c.arc(0, 0, .315 * b, 0, 7)
        c.stroke()
        c.set_line_width(.05 * b)
        for i in range(3):
            a = i * 2 * math.pi / 3 - math.pi / 2
            c.move_to(.07 * b * math.cos(a), .07 * b * math.sin(a))
            c.line_to(.30 * b * math.cos(a), .30 * b * math.sin(a))
        c.stroke()
        c.arc(0, 0, .09 * b, 0, 7)
        c.fill()

    def _tile_terminal(self, c, b):
        self._tile_base(c, b, "#d9d9dc", "#a6a6ab")
        squircle(c, .045 * b, .045 * b, .91 * b)
        g = cairo.LinearGradient(0, 0, 0, b)
        g.add_color_stop_rgb(0, .22, .22, .24)
        g.add_color_stop_rgb(1, .07, .07, .08)
        c.set_source(g)
        c.fill()
        c.set_source_rgb(1, 1, 1)
        c.set_line_width(.055 * b)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.move_to(.22 * b, .27 * b)
        c.line_to(.34 * b, .37 * b)
        c.line_to(.22 * b, .47 * b)
        c.move_to(.42 * b, .48 * b)
        c.line_to(.60 * b, .48 * b)
        c.stroke()

    def _tile_calendar(self, c, b):
        self._tile_base(c, b, "#ffffff", "#f4f4f6")
        k = b / self.t.scale
        self.text(c, time.strftime("%b").upper(), b / 2, b * .22, k * .19,
                  hexrgb("#ff3b30"), 600, .5)
        self.text(c, time.strftime("%-d"), b / 2, b * .60, k * .52,
                  (.12, .12, .13), 300, .5)

    def _tile_store(self, c, b):
        self._tile_base(c, b, "#33c1fd", "#1668f2")
        c.set_source_rgb(1, 1, 1)
        rounded(c, .27 * b, .40 * b, .46 * b, .36 * b, .06 * b)
        c.fill()
        c.set_line_width(.05 * b)
        c.arc(.5 * b, .40 * b, .125 * b, math.pi, 0)
        c.stroke()

    def _tile_downloads(self, c, b):
        for top, lo, hi in ((.14, "#3f9fe8", "#2f8fdc"),
                            (.27, "#7fcbfa", "#4aa9ee")):
            if top < .2:                        # the tab and back of a folder
                rounded(c, .02 * b, top * b, .42 * b, .3 * b, .06 * b)
                c.set_source_rgb(*hexrgb(lo))
                c.fill()
                rounded(c, .02 * b, (top + .07) * b, .96 * b, .6 * b, .06 * b)
            else:
                rounded(c, .02 * b, top * b, .96 * b, .60 * b, .06 * b)
            g = cairo.LinearGradient(0, top * b, 0, .87 * b)
            g.add_color_stop_rgb(0, *hexrgb(lo))
            g.add_color_stop_rgb(1, *hexrgb(hi))
            c.set_source(g)
            c.fill()
        c.set_source_rgba(.07, .36, .62, .75)
        c.set_line_width(.07 * b)
        c.set_line_cap(cairo.LINE_CAP_ROUND)
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.move_to(.5 * b, .40 * b)
        c.line_to(.5 * b, .72 * b)
        c.move_to(.36 * b, .59 * b)
        c.line_to(.5 * b, .73 * b)
        c.line_to(.64 * b, .59 * b)
        c.stroke()

    def _tile_trash(self, c, b):
        g = cairo.LinearGradient(.15 * b, 0, .85 * b, 0)
        for o, v in ((0, .80), (.35, .97), (.7, .90), (1, .74)):
            g.add_color_stop_rgba(o, v, v, v + .02, .92)
        c.move_to(.16 * b, .13 * b)
        c.line_to(.84 * b, .13 * b)
        c.line_to(.75 * b, .93 * b)
        c.curve_to(.74 * b, .99 * b, .26 * b, .99 * b, .25 * b, .93 * b)
        c.close_path()
        c.set_source(g)
        c.fill()
        c.set_source_rgba(.45, .46, .5, .35)
        c.set_line_width(max(1, .014 * b))
        for i in range(1, 7):
            u = i / 7
            c.move_to(b * (.16 + .68 * u), .2 * b)
            c.line_to(b * (.255 + .49 * u), .93 * b)
        c.stroke()
        c.save()
        c.translate(.5 * b, .13 * b)
        c.scale(1, .17)
        c.arc(0, 0, .355 * b, 0, 7)
        c.restore()
        c.set_source_rgba(.62, .63, .67, 1)
        c.fill_preserve()
        c.set_source_rgb(.97, .97, .98)
        c.set_line_width(.035 * b)
        c.stroke()

    def _tile_trashfull(self, c, b):
        for x, y, r, v in ((.36, .10, .13, .97), (.55, .06, .15, .92),
                           (.68, .12, .11, .98)):
            c.move_to((x - r) * b, (y + .1) * b)
            c.line_to((x - r * .5) * b, (y - r * .6) * b)
            c.line_to((x + r * .4) * b, (y - r * .4) * b)
            c.line_to((x + r) * b, (y + .1) * b)
            c.close_path()
            c.set_source_rgb(v, v, v)
            c.fill_preserve()
            c.set_source_rgba(0, 0, 0, .15)
            c.set_line_width(1)
            c.stroke()
        self._tile_trash(c, b)

    def app_tile(self, app, size):
        """Tile for an apps.App, using the hand-drawn icons where they exist."""
        return self.tile_for(app.key, app.gicon, size,
                             app.windows[0] if app.windows else None)

    def tile_for(self, key, gicon, size, win=None):
        k = key.lower()
        special = None
        if k in ("thunar", "org.gnome.nautilus", "nautilus", "pcmanfm"):
            special = "finder"
        elif "terminal" in k or k in ("xterm", "uxterm", "kitty", "alacritty"):
            special = "terminal"
        elif k in ("org.xfce.orage", "orage", "org.gnome.calendar"):
            special = "calendar"
        elif k in ("xfce4-settings-manager", "xfce-settings-manager"):
            special = "settings"
        elif k in ("mx-packageinstaller", "org.gnome.software", "synaptic"):
            special = "store"
        if special:
            return self.tile(special, size)
        pb = win.get_icon() if win and not gicon else None
        return self.tile("app:" + k, size, gicon, pb)

    # ---- menus and widgets
    def install_css(self):
        c, k = self.t.c, self.t.scale
        px = lambda v: f"{max(1, round(v * k))}px"
        dark = self.t.dark
        hover = "rgba(255,255,255,.18)" if dark else "rgba(0,0,0,.10)"
        css = f"""
        * {{ font-family: "{self.t.font}"; font-size: {px(13)};
             -gtk-icon-shadow: none; text-shadow: none; }}
        window.shell {{ background: transparent; color: {c['text']}; }}
        window.plain {{ background: {c['window']}; color: {c['text']}; }}
        menubar.mac {{ background: transparent; box-shadow: none; border: none;
                       padding: 0; margin: 0; }}
        menubar.mac > menuitem {{ padding: 0 {px(10)}; margin: 0;
             min-height: {self.t.bar_h}px; color: {c['text']};
             border-radius: {px(4)}; border: none; box-shadow: none; }}
        menubar.mac > menuitem:hover {{ background: {hover}; box-shadow: none;
             border: none; color: {c['text']}; }}
        menubar.mac > menuitem.app label {{ font-weight: bold; }}
        menu, .menu {{ background: {c['menu']}; color: {c['menu_fg']};
             padding: {px(5)} 0; margin: 0; box-shadow: none;
             border: 1px solid {c['border_off']}; border-radius: {px(6)}; }}
        menu menuitem {{ padding: {px(3)} {px(9)}; margin: 0 {px(5)};
             min-height: {px(16)}; border-radius: {px(4)};
             color: {c['menu_fg']}; }}
        menu menuitem:hover {{ background: {self.t.accent}; color: #fff; }}
        menu menuitem:disabled {{ color: {c['menu_grey']}; }}
        menu menuitem label.key {{ color: {c['menu_grey']}; }}
        menu menuitem:hover label.key {{ color: #fff; }}
        menu separator {{ background: {c['menu_line']}; min-height: 1px;
             margin: {px(5)} {px(13)}; }}
        label {{ color: inherit; }}
        label.title {{ font-weight: bold; font-size: {px(13)}; }}
        label.big {{ font-weight: bold; font-size: {px(24)}; }}
        label.sub {{ color: {c['subtle']}; font-size: {px(11)}; }}
        button.push {{ background: {c['card']}; color: {c['text']};
             background-image: none; border: 1px solid {c['border_off']};
             border-radius: {px(6)}; padding: {px(3)} {px(14)};
             min-height: {px(18)}; box-shadow: none; }}
        button.push:hover {{ background-image: image({hover}); }}
        button.default {{ background: {self.t.accent}; color: #fff;
             border-color: {self.t.accent}; }}
        calendar {{ background: transparent; border: none;
             color: {c['text']}; padding: {px(4)}; }}
        calendar:selected {{ background: {self.t.accent}; color: #fff;
             border-radius: {px(5)}; }}
        list {{ background: {c['field']}; color: {c['text']}; }}
        list row {{ padding: {px(5)} {px(8)}; }}
        list row:selected {{ background: {self.t.accent}; color: #fff; }}
        """
        prov = Gtk.CssProvider()
        prov.load_from_data(css.encode())
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(), prov, Gtk.STYLE_PROVIDER_PRIORITY_USER + 1)

    def menu(self, entries):
        """Build a Gtk.Menu from (label, action[, key text]) tuples.

        None is a separator; an action may be a list (submenu) or None
        (greyed out).
        """
        m = Gtk.Menu()
        for e in entries:
            if e is None:
                m.append(Gtk.SeparatorMenuItem())
                continue
            label, action, key = (tuple(e) + ("",))[:3]
            it = Gtk.MenuItem()
            box = Gtk.Box(spacing=self.px(28))
            lab = Gtk.Label(label=label, xalign=0)
            box.pack_start(lab, True, True, 0)
            if key:
                k = Gtk.Label(label=key, xalign=1)
                k.get_style_context().add_class("key")
                box.pack_end(k, False, False, 0)
            it.add(box)
            if isinstance(action, list):
                it.set_submenu(self.menu(action))
            elif action is None:
                it.set_sensitive(False)
            else:
                it.connect("activate", lambda _i, a=action: GLib.idle_add(
                    lambda: a() and False))
            m.append(it)
        m.connect("map", self._round_menu)
        m.show_all()
        return m

    def _round_menu(self, m):
        def go():
            top = m.get_toplevel()
            gw = top.get_window()
            if gw:
                shape_window(gw, top.get_allocated_width(),
                             top.get_allocated_height(), self.px(6))
            return False
        go()
        GLib.idle_add(go)


def region(w, h, draw):
    s = cairo.ImageSurface(cairo.FORMAT_A8, max(1, w), max(1, h))
    c = cairo.Context(s)
    draw(c)
    s.flush()
    return Gdk.cairo_region_create_from_surface(s)


def shape_window(gdkwin, w, h, r):
    def d(c):
        rounded(c, 0, 0, w, h, r)
        c.fill()
    gdkwin.shape_combine_region(region(w, h, d), 0, 0)


class Popup(Gtk.Window):
    """A borderless window above everything that takes keyboard and mouse.

    It bypasses the window manager, so opening one never changes which program
    has the focus.  Clicking outside or pressing Escape closes it.
    """
    current = None
    gestures = None     # told about trackpad gestures while this has the mouse

    def __init__(self, kit, w, h, x, y, radius=0, grab=True, tint=None):
        super().__init__(type=Gtk.WindowType.POPUP)
        if grab and Popup.current:
            Popup.current.close()
        self.kit, self.w, self.h, self.x, self.y = kit, w, h, x, y
        self.radius, self.grab, self.tint = radius, grab, tint
        self.on_close = None
        self.seat = None
        self.alive = True
        self.get_style_context().add_class("shell")
        self.set_app_paintable(True)
        self.set_default_size(w, h)
        self.set_size_request(w, h)
        self.move(x, y)
        self.add_events(Gdk.EventMask.BUTTON_PRESS_MASK
                        | Gdk.EventMask.BUTTON_RELEASE_MASK
                        | Gdk.EventMask.POINTER_MOTION_MASK
                        | Gdk.EventMask.SCROLL_MASK
                        | Gdk.EventMask.SMOOTH_SCROLL_MASK
                        | Gdk.EventMask.TOUCHPAD_GESTURE_MASK
                        | Gdk.EventMask.KEY_PRESS_MASK)
        self.connect("event", self._gesture)
        self.connect("draw", self._draw)
        self.connect("key-press-event", self._key)
        self.connect("button-press-event", self._press)
        if grab:
            Popup.current = self

    def open(self):
        self.show_all()
        gw = self.get_window()
        gw.move_resize(self.x, self.y, self.w, self.h)
        if self.radius:
            shape_window(gw, self.w, self.h, self.radius)
        gw.raise_()
        self.tries = 0
        if self.grab and not self._grab():
            GLib.timeout_add(15, self._grab_later)
        return self

    def _grab(self):
        self.seat = Gdk.Display.get_default().get_default_seat()
        ok = self.seat.grab(self.get_window(), Gdk.SeatCapabilities.ALL, True,
                            None, None, None) == Gdk.GrabStatus.SUCCESS
        if ok:
            self.grab_add()
        return ok

    def _grab_later(self):
        """fvwm holds the keyboard until the shortcut key is released."""
        self.tries += 1
        return self.alive and not self._grab() and self.tries < 200

    def close(self):
        if not self.alive:
            return
        self.alive = False
        if Popup.current is self:
            Popup.current = None
        if self.grab and self.seat:
            self.seat.ungrab()
            self.grab_remove()
        Gdk.flush()
        if self.on_close:
            self.on_close()
        self.destroy()

    def _gesture(self, _w, e):
        if self.gestures and e.type in (Gdk.EventType.TOUCHPAD_SWIPE,
                                        Gdk.EventType.TOUCHPAD_PINCH):
            self.gestures.from_gtk(e)
            return True
        return False

    def _draw(self, _w, c):
        self.kit.paint_wall(c, self.x, self.y)
        t = self.kit.t
        c.set_source_rgba(*(self.tint or (*hexrgb(t.c["window"]), .80)))
        c.paint()
        self.paint(c)
        if self.radius:
            rounded(c, .5, .5, self.w - 1, self.h - 1, self.radius)
            c.set_source_rgba(*t.c["edge"])
            c.set_line_width(1)
            c.stroke()
        return False

    def _press(self, _w, e):
        gx, gy = e.x_root - self.x, e.y_root - self.y
        if not (0 <= gx < self.w and 0 <= gy < self.h):
            self.close()
            return True
        return self.click(gx, gy, e)

    def _key(self, _w, e):
        if e.keyval == Gdk.KEY_Escape:
            self.close()
            return True
        return self.key(e)

    def paint(self, c):
        pass

    def click(self, x, y, e):
        return False

    def key(self, e):
        return False


def label(text, *classes, **kw):
    lab = Gtk.Label(label=text, **kw)
    for k in classes:
        lab.get_style_context().add_class(k)
    return lab


def button(text, action, default=False):
    b = Gtk.Button(label=text)
    b.get_style_context().add_class("push")
    if default:
        b.get_style_context().add_class("default")
    b.connect("clicked", lambda _b: action())
    return b


def confirm(kit, title, text, verb, action):
    """The compact, centred alert of recent macOS versions."""
    px, m = kit.px, kit.mon
    w, h = px(260), px(236)
    p = Popup(kit, w, h, m.x + (m.width - w) // 2,
              m.y + (m.height - h) // 3, px(12),
              tint=(*hexrgb(kit.t.c["window"]), .96))
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=px(8),
                  margin=px(16))
    img = Gtk.Image.new_from_surface(kit.tile("settings", px(56)))
    box.pack_start(img, False, False, 0)
    box.pack_start(label(title, "title", wrap=True, max_width_chars=24,
                         justify=Gtk.Justification.CENTER), False, False, 0)
    box.pack_start(label(text, "sub", wrap=True, max_width_chars=30,
                         justify=Gtk.Justification.CENTER), False, False, 0)

    def go():
        p.close()
        action()
    row = Gtk.Box(spacing=px(8), homogeneous=True)
    row.pack_start(button("Cancel", p.close), True, True, 0)
    row.pack_start(button(verb, go, True), True, True, 0)
    box.pack_end(row, False, False, 0)
    p.add(box)

    def key(e):
        if e.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            go()
            return True
        return False
    p.key = key
    p.open()
