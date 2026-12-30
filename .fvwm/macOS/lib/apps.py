"""Match windows to installed programs, and keep per-program window lists."""
import os

from gi.repository import Gio, GLib, Wnck

TERMINALS = {"xterm", "uxterm", "kitty", "alacritty", "st", "urxvt", "konsole",
             "foot", "wezterm", "org.wezfurlong.wezterm", "ghostty"}
RENAME = {"thunar": "Finder"}
SELF = {"macshell", "macshelldialog"}


class App:
    def __init__(self, key, name, info=None):
        self.key, self.name, self.info = key, name, info
        self.windows = []       # most recently used first

    @property
    def gicon(self):
        return self.info.get_icon() if self.info else None


class Apps:
    def __init__(self):
        self.by_id, self.index = {}, {}
        self.running = {}       # key -> App, in launch order
        self.recent = []        # app keys, most recently used first
        self.hidden = set()     # windows hidden with Cmd+H, not minimised
        self.reload()

    def reload(self):
        self.by_id.clear()
        self.index.clear()
        for info in Gio.AppInfo.get_all():
            i = (info.get_id() or "").removesuffix(".desktop")
            if not i:
                continue
            self.by_id[i.lower()] = info
            exe = os.path.basename(info.get_executable() or "").lower()
            keys = [(info.get_startup_wm_class() or "").lower(), i.lower(),
                    i.lower().rsplit(".", 1)[-1]]
            if info.should_show():
                keys.append(exe)
            for rank, k in enumerate(keys):
                if k and (k not in self.index or rank < self.index[k][0]):
                    self.index[k] = (rank, info)

    def find(self, ident):
        i = ident.lower().removesuffix(".desktop")
        return self.by_id.get(i) or (self.index.get(i) or (0, None))[1]

    def app_for(self, win):
        group = (win.get_class_group_name() or "").lower()
        inst = (win.get_class_instance_name() or "").lower()
        info = None
        for k in (group, inst):
            if k and k in self.index:
                info = self.index[k][1]
                break
        key = ((info.get_id() or "").removesuffix(".desktop").lower()
               if info else group or inst or "window")
        if key in self.running:
            return self.running[key]
        if info:
            name = info.get_name()
        else:
            name = (win.get_class_group_name() or win.get_name() or "Window")
        app = App(key, RENAME.get(key, name[:1].upper() + name[1:]), info)
        self.running[key] = app
        return app

    @staticmethod
    def wanted(win):
        if (win.get_class_group_name() or "").lower() in SELF:
            return False
        t = win.get_window_type()
        return t in (Wnck.WindowType.NORMAL, Wnck.WindowType.DIALOG,
                     Wnck.WindowType.UTILITY) and not win.is_skip_tasklist()

    def refresh(self, screen):
        order = {}
        for a in self.running.values():
            for n, w in enumerate(a.windows):
                order[w.get_xid()] = n
            a.windows = []
        live = set()
        for w in screen.get_windows():
            if self.wanted(w):
                self.app_for(w).windows.append(w)
                live.add(w.get_xid())
        for k in [k for k, a in self.running.items() if not a.windows]:
            del self.running[k]
        for a in self.running.values():
            a.windows.sort(key=lambda w: order.get(w.get_xid(), -1))
        self.hidden = {x for x in self.hidden if x in live}
        self.recent = [k for k in self.recent if k in self.running]
        self.recent += [k for k in self.running if k not in self.recent]

    def focused(self, win):
        """Record a focus change; returns the App or None."""
        if not win or not self.wanted(win):
            return None
        app = self.app_for(win)
        app.windows = [win] + [w for w in app.windows if w != win]
        self.recent = [app.key] + [k for k in self.recent if k != app.key]
        self.hidden.discard(win.get_xid())
        return app

    @staticmethod
    def is_terminal(app):
        return bool(app) and ("terminal" in app.key or app.key in TERMINALS)


def launch(info, files=None):
    from system import spawn
    try:
        info.launch(files or [], None)
    except GLib.Error as e:
        print("MacShell:", e.message)
        if info.get_commandline():
            spawn(info.get_commandline().split("%")[0])
