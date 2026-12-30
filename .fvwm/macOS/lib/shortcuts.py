"""What each Mac shortcut becomes in the program that has the focus.

The fvwm config sends every Cmd or Option shortcut here as a general "Ctrl"
equivalent.  The tables below adjust it for programs that differ.  A value may
hold several keys to type in turn, "!command" to run instead, or "" to ignore.
"""

# Only these reach a terminal: anything else would arrive in the shell as a
# control character, and Ctrl+Z, for one, suspends the running program.
TERMINAL = {
    "ctrl+c": "ctrl+shift+c", "ctrl+v": "ctrl+shift+v",
    "ctrl+t": "ctrl+shift+t", "ctrl+n": "ctrl+shift+n",
    "ctrl+f": "ctrl+shift+f", "ctrl+w": "ctrl+shift+w",
    "ctrl+a": "ctrl+shift+a",
    "ctrl+plus": "ctrl+plus", "ctrl+minus": "ctrl+minus", "ctrl+0": "ctrl+0",
    # Clear the screen: bound in .zshrc.os_linux, .bashrc.os_linux and
    # .tmux.conf, because Ctrl+L moves between panes in tmux.
    "ctrl+k": "ctrl+alt+k",
    "Home": "Home", "End": "End",
    "ctrl+Home": "shift+Home", "ctrl+End": "shift+End",     # scroll
    "ctrl+Left": "Escape b", "ctrl+Right": "Escape f",      # by word
    "ctrl+BackSpace": "Escape BackSpace",
    "ctrl+Delete": "Escape d",
    "shift+Home BackSpace": "ctrl+u",
}
TABS = {"ctrl+Page_Up", "ctrl+Page_Down", *(f"alt+{n}" for n in range(1, 10))}
NO_TABS = {"xterm", "uxterm", "st", "urxvt", "foot", "alacritty"}

# By program: the start of its .desktop file name.
PROGRAMS = {
    "thunar": {                                 # works like the Finder
        "ctrl+Home": "alt+Up", "ctrl+End": "Return",
        "shift+Home BackSpace": "Delete", "ctrl+i": "alt+Return",
        "ctrl+shift+period": "ctrl+h", "ctrl+shift+g": "ctrl+l",
        "ctrl+comma": "!thunar-settings", "ctrl+d": "",
    },
    "firefox": {"ctrl+comma": "!firefox about:preferences"},
    "xfce4-terminal": {
        "ctrl+comma": "!xfce4-terminal --preferences",
        "ctrl+shift+w": "ctrl+shift+q",         # close the window
        # Find next and previous have no keys of their own, so these need the
        # lines from the README in ~/.config/xfce4/terminal/accels.scm.
        "ctrl+g": "ctrl+shift+g", "ctrl+shift+g": "ctrl+alt+shift+g",
    },
    "geany": {"ctrl+comma": "ctrl+alt+p", "ctrl+shift+z": "ctrl+y"},
    "libreoffice": {"ctrl+comma": "alt+F12", "ctrl+shift+z": "ctrl+y"},
}


def translate(combo, app="", terminal=False):
    """The keys to type, "!command", or "" when there is no equivalent."""
    for name, table in PROGRAMS.items():
        if app.startswith(name) and combo in table:
            return table[combo]
    if terminal:
        if combo in TABS and app not in NO_TABS:
            return combo
        return TERMINAL.get(combo, "")
    return combo
