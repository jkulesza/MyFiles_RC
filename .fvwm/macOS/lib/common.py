"""Settings, theme colours and paths shared by every part of the desktop."""
import configparser
import os
import shutil
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "cache")
STATE = os.path.join(ROOT, "state.ini")
SPACES = 4


def load():
    cp = configparser.ConfigParser(interpolation=None)
    cp.read([os.path.join(ROOT, "settings.ini"), STATE])
    return cp


def save_state(section, key, value):
    """Remember a run-time choice without rewriting the user's settings.ini."""
    st = configparser.ConfigParser(interpolation=None)
    st.read(STATE)
    if not st.has_section(section):
        st.add_section(section)
    st.set(section, key, value)
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        f.write("# Written by the desktop; delete to return to settings.ini.\n")
        st.write(f)
    os.replace(tmp, STATE)


AUTO = {
    "terminal": ["x-terminal-emulator", "xfce4-terminal", "xterm"],
    "browser": ["firefox", "x-www-browser", "chromium"],
    "files": ["thunar", "nautilus", "pcmanfm", "dolphin"],
    "settings": ["xfce4-settings-manager", "gnome-control-center", "mx-tools"],
    "store": ["mx-packageinstaller", "gnome-software", "synaptic"],
}


def app(cp, name):
    cmd = cp.get("apps", name, fallback="auto").strip()
    if cmd and cmd != "auto":
        return cmd
    if name == "lock":
        if os.environ.get("XDG_SEAT_PATH") and shutil.which("dm-tool"):
            return "dm-tool lock"
        return "loginctl lock-session"
    for c in AUTO[name]:
        if shutil.which(c):
            return c
    return "true"


def pick_font(cp):
    have = subprocess.run(["fc-list", ":", "family"], capture_output=True,
                          text=True).stdout
    fams = {f.strip().lower() for line in have.splitlines()
            for f in line.split(",")}
    for f in cp.get("general", "fonts", fallback="").split(","):
        if f.strip().lower() in fams:
            return f.strip()
    return "Sans"


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


PALETTE = {
    "light": dict(
        title="#ececec", title_off="#f6f6f6", title_fg="#3d3d3d",
        title_fg_off="#b0b0b0", title_line="#d2d2d2", title_top="#f8f8f8",
        border="#a9a9a9", border_off="#c4c4c4",
        light_off="#d3d3d3", light_off_rim="#c2c2c2",
        menu="#f0f0f1", menu_fg="#1f1f1f", menu_grey="#a5a5a7",
        menu_line="#c4c4c6", window="#ececec", text="#1d1d1f",
        subtle="#6e6e73", field="#ffffff", card="#ffffff",
        bar_tint=(1, 1, 1, .52), dock_tint=(1, 1, 1, .34),
        rim=(1, 1, 1, .45), edge=(0, 0, 0, .18)),
    "dark": dict(
        title="#383838", title_off="#2b2b2b", title_fg="#dedede",
        title_fg_off="#6f6f6f", title_line="#1c1c1c", title_top="#4e4e4e",
        border="#575757", border_off="#454545",
        light_off="#55565a", light_off_rim="#5f6064",
        menu="#2d2d2f", menu_fg="#f0f0f0", menu_grey="#77777a",
        menu_line="#4a4a4d", window="#2a2a2c", text="#f2f2f3",
        subtle="#a0a0a6", field="#1e1e20", card="#3a3a3c",
        bar_tint=(.09, .09, .11, .58), dock_tint=(.12, .12, .14, .44),
        rim=(1, 1, 1, .20), edge=(0, 0, 0, .5)),
}


class Theme:
    def __init__(self, cp=None):
        self.cp = cp = cp or load()
        self.scale = max(.75, min(4, cp.getfloat("general", "scale", fallback=1)))
        self.appearance = cp.get("general", "appearance", fallback="light")
        if self.appearance not in PALETTE:
            self.appearance = "light"
        self.dark = self.appearance == "dark"
        self.accent = cp.get("general", "accent", fallback="#0a64d8")
        self.c = PALETTE[self.appearance]
        self.font = pick_font(cp)
        self.bar_h = self.px(24)
        self.title_h = self.px(28)

    def px(self, points):
        return max(1, round(points * self.scale))
