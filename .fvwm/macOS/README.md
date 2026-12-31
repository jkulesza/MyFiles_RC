# macOS look and feel for FVWM3

Modelled on macOS Big Sur to Sequoia, before "Liquid Glass".

## Turn it on

`~/.fvwm/config` contains the line

    Read macOS/config

so this setup loads at the next login (or fvwm restart). Delete that file to go
back to the fvwm default. Needs Python 3 with GTK 3, Wnck, cairo and Pillow.

Window shadows are drawn by the picom compositor, if it is
installed; set `shadows = no` in `settings.ini` to do without. `fonts-inter`, the closest free match to Apple's
San Francisco font, is picked up automatically if installed.

    sudo apt install picom fonts-inter      # optional

## Settings

Edit `settings.ini`, then right-click the desktop and choose **Reload FVWM**.
Choices made in the interface (dark mode, wallpaper, Dock contents) are kept in
`state.ini`, which overrides `settings.ini`; delete it to start afresh.
Your own fvwm commands can go in `local.config`.

To change the wallpaper, use **Desktop** in System Settings (Xfce's chooser) or
right-click the desktop and choose **Change Wallpaper**. Of Xfce's choices, the
picture, style and first color apply; timed changes and gradients do not.

Text inside programs follows `scale`, for programs opened after a reload; set
`program_dpi` to change it alone. The screen locks before the computer sleeps
(`lock_on_sleep`).

Do not run a system-wide key remapper such as keyd alongside this: it changes
Cmd before fvwm sees it.

Firefox draws its own window buttons. Run `bin/macos-firefox` once and restart
Firefox to make them match (`--remove` undoes it).

## Shortcuts

Cmd is the Super/Windows key, Option is Alt.

| Keys | Action |
|---|---|
| Cmd+Space | Spotlight (see below) |
| Cmd+Tab, Cmd+\` | Switch program / switch window of one program |
| Cmd+Q, W, M, H | Quit, close, minimise, hide |
| Option+Cmd+H, Option+Cmd+Esc | Hide others, Force Quit |
| Ctrl+Up or F3, Ctrl+Down | Mission Control, windows of this program |
| Ctrl+Left / Right, Ctrl+1 to 4 | Move between the desktop and full-screen windows |
| F4, F11 | Launchpad, show desktop |
| Ctrl+Cmd+F | Full screen (top edge reveals the menu and title bars) |
| Ctrl+Cmd+Left / Right / Up / C | Left half, right half, fill, centre |
| Shift+Cmd+3 / 4 / 5 | Screenshot of screen, area, current window (add Ctrl to copy) |
| Cmd+1 to 9, Shift+Cmd+[ / ] | Go to a tab, previous / next tab |
| Cmd+arrows, Option+Left / Right | Start or end of line or text, by word (add Shift to select) |
| Cmd+Backspace, Option+Backspace | Delete to start of line, delete word |
| Cmd+, | Settings, in Firefox, Thunar, Terminal, Geany and LibreOffice |
| Option+Cmd+D | Dock hiding on or off |
| Ctrl+Cmd+Q, Shift+Cmd+Q | Lock, log out |
| Ctrl+F2 | Menu bar from the keyboard |
| Cmd+C, V, X, Z, A, S, F, T, N ... | Sent to programs as Ctrl shortcuts |
| Cmd+click | Ctrl+click: open a link in a new tab, add to the selection |

Trackpad, with three or four fingers (`gestures = no` to stop):

| Gesture | Action |
|---|---|
| Swipe left / right | Next / previous Space (the desktop, then full-screen windows) |
| Swipe up / down | Mission Control / windows of this program |
| Pinch / spread | Launchpad / show desktop |
| Swipe left / right in Launchpad (two fingers or more) | Turn the page |

Two-finger gestures are left to programs: Firefox has back, forward and zoom.
`natural_scrolling` in `settings.ini` sets which way two-finger scrolling goes.
How far to swipe or pinch is set at the top of `lib/gestures.py`.

There is one desktop. A window that goes full screen gets a Space of its own to
the right of it, which goes away when the window leaves full screen, is minimised
or closes. Windows opened from there appear on the desktop.

Windows: drag one to the left or right edge of the screen to fill that half,
or up to the menu bar to fill the space between it and the Dock (not full
screen). Drag it away again to get its old size back. Escape cancels a drag.

Dock: drag an icon sideways to move it, or up and off the Dock to remove it.
Dragging an open program that is not kept in the Dock keeps it there. Right-click
the Trash to bring back Launchpad, System Settings or Downloads. Clicking
Downloads lists the newest files.

Mouse: the green button goes full screen; hold or right-click it for tiling,
Option-click it (or double-click the title bar) to zoom. Drag with
Ctrl+Cmd held to move a window from anywhere, or with the right button to resize.

Shift+Cmd+4: drag out an area (hold Space to move it), or press Space first and
click a window. Escape cancels.

Spotlight finds programs and files in your home folder by name (Cmd+Return shows
a file in its folder), opens a typed path, does sums (`15% of 80`, `80 + 15%`),
converts units (`5 km in miles`, `72f`) and searches the web. Return on an answer
copies it. Hidden files are not searched, and US sizes are used for cups and
gallons.

In terminals, Cmd shortcuts with no terminal meaning are ignored rather than
passed to the shell. `lib/shortcuts.py` holds these and other per-program keys.

Xfce Terminal also has Ctrl+Tab, Cmd+Shift+W (close window) and Cmd+G,
Cmd+Shift+G (find next, previous). The last two need these lines in
`~/.config/xfce4/terminal/accels.scm`, then a restart of the terminal:

    (gtk_accel_path "<Actions>/terminal-window/search-next" "<Primary><Shift>g")
    (gtk_accel_path "<Actions>/terminal-window/search-prev" "<Primary><Shift><Alt>g")

These take over some keys programs may use: F3, F4, F11, Ctrl+arrows, Ctrl+1 to 4
and Option+Left/Right. Remove lines from section 9 of `config` to free them.

## How it fits together

- `config`: window behaviour, decorations, menus, mouse and keys (plain fvwm)
- `bin/MacShell` with `lib/`: fvwm module for the menu bar, Dock and overlays
- `bin/MacCorners`: fvwm module for rounded corners and easy-to-grab edges
- `bin/macos-assets`: draws title bars, buttons and wallpaper into `cache/`
- `bin/macos-shadows`, `picom.conf`: shadows, fades and smooth corners
- `xdg/`, `share/`: GTK 3 theme used only by programs started in this session

## Known differences

- The File, Edit and View menus send standard shortcuts to the program; X11
  programs do not hand their real menus over, so they also keep their own.
- Title bar buttons show their symbols when pressed, not on hover.
- Spotlight has no currency rates or dictionary, and there is no screen recording.
- The menu bar has no system tray.
- Switching dark mode restyles running programs only after they are restarted.
- The menu bar and Dock appear on the primary monitor only.
