"""Xlib calls GTK does not offer: synthetic keys and window redirection."""
import contextlib
import ctypes as C
from ctypes.util import find_library

X = C.CDLL(find_library("X11") or "libX11.so.6")
XTST = C.CDLL(find_library("Xtst") or "libXtst.so.6")
try:
    XCOMP = C.CDLL(find_library("Xcomposite") or "libXcomposite.so.1")
except OSError:
    XCOMP = None
XID = C.c_ulong
X.XOpenDisplay.restype = C.c_void_p
X.XOpenDisplay.argtypes = [C.c_char_p]
X.XStringToKeysym.restype = XID
X.XDefaultRootWindow.restype = XID
X.XDefaultRootWindow.argtypes = [C.c_void_p]
X.XKeysymToKeycode.argtypes = [C.c_void_p, XID]
X.XKeysymToKeycode.restype = C.c_ubyte
X.XQueryKeymap.argtypes = [C.c_void_p, C.c_char_p]


class Attributes(C.Structure):          # XWindowAttributes
    _fields_ = [(n, C.c_int) for n in ("x", "y", "width", "height", "border",
                                       "depth")] \
        + [("visual", C.c_void_p), ("root", XID)] \
        + [(n, C.c_int) for n in ("klass", "bit_gravity", "win_gravity",
                                  "backing_store")] \
        + [("planes", C.c_ulong), ("pixel", C.c_ulong),
           ("save_under", C.c_int), ("colormap", XID),
           ("map_installed", C.c_int), ("map_state", C.c_int),
           ("all_events", C.c_long), ("your_events", C.c_long),
           ("no_propagate", C.c_long), ("override", C.c_int),
           ("screen", C.c_void_p)]


X.XGetWindowAttributes.argtypes = [C.c_void_p, XID, C.POINTER(Attributes)]
X.XSync.argtypes = [C.c_void_p, C.c_int]
X.XFree.argtypes = [C.c_void_p]
X.XQueryTree.argtypes = [C.c_void_p, XID, C.POINTER(XID), C.POINTER(XID),
                         C.POINTER(C.POINTER(XID)), C.POINTER(C.c_uint)]
for f in (XTST.XTestFakeKeyEvent, XTST.XTestFakeButtonEvent):
    f.argtypes = [C.c_void_p, C.c_uint, C.c_int, C.c_ulong]
if XCOMP:
    for f in (XCOMP.XCompositeRedirectSubwindows,
              XCOMP.XCompositeUnredirectSubwindows):
        f.argtypes = [C.c_void_p, XID, C.c_int]

MODS = ["Super_L", "Super_R", "Alt_L", "Alt_R", "Meta_L", "Control_L",
        "Control_R", "Shift_L", "Shift_R"]
NAMES = {"ctrl": "Control_L", "shift": "Shift_L", "alt": "Alt_L"}


class XKeys:
    def __init__(self, later):
        """later(milliseconds, function) schedules a one-shot callback."""
        self.d = X.XOpenDisplay(None)
        self.root = X.XDefaultRootWindow(self.d)
        self.later = later
        self.mods = {k for k in map(self.code, MODS) if k}
        self.redirected = False

    def code(self, name):
        return X.XKeysymToKeycode(self.d, X.XStringToKeysym(name.encode()))

    def down(self):
        b = C.create_string_buffer(32)
        X.XQueryKeymap(self.d, b)
        return {i for i in range(256) if b.raw[i >> 3] >> (i & 7) & 1}

    def fake(self, key, press):
        XTST.XTestFakeKeyEvent(self.d, key, press, 0)

    def send(self, text):
        """Type e.g. "ctrl+c" even while Cmd and the pressed key are held.

        Several keys can be given, separated by spaces.
        """
        steps = []
        for combo in text.split():
            *mods, key = combo.split("+")
            if key == "plus":
                mods, key = mods + ["shift"], "equal"
            code = self.code(key)
            if not code:
                return
            steps.append(([self.code(NAMES[m]) for m in mods], code))
        with self.released():
            for mods, code in steps:
                for m in mods:
                    self.fake(m, 1)
                self.fake(code, 1)
                self.fake(code, 0)
                for m in reversed(mods):
                    self.fake(m, 0)

    def click(self, button, mod=None):
        """Click where the pointer is, holding mod instead of Cmd."""
        with self.released():
            if mod:
                self.fake(self.code(NAMES[mod]), 1)
            XTST.XTestFakeButtonEvent(self.d, button, 1, 0)
            XTST.XTestFakeButtonEvent(self.d, button, 0, 0)
            if mod:
                self.fake(self.code(NAMES[mod]), 0)

    @contextlib.contextmanager
    def released(self):
        """Let go of all held keys for a moment, then press Cmd etc. again.

        This also ends the keyboard grab that fvwm holds until the shortcut's
        key goes up, so that the program sees what is typed.
        """
        held = self.down()
        for k in held:
            self.fake(k, 0)
        yield
        # Cmd is still physically down, so press it again for the next shortcut.
        restore = held & self.mods
        for k in restore:
            self.fake(k, 1)
        X.XSync(self.d, 0)
        if restore:
            self.later(40, lambda: self.unstick(restore))

    def unstick(self, keys):
        """Let go of any modifier released in the instant we re-pressed it."""
        phys = self.physical()
        if phys is None:
            return
        for k in keys & self.down():
            if k not in phys:
                self.fake(k, 0)
        X.XSync(self.d, 0)

    def physical(self):
        """Keys held on real keyboards, ignoring the XTEST pseudo-device."""
        import re
        import subprocess
        try:
            ls = subprocess.run(["xinput", "list", "--short"], text=True,
                                capture_output=True, timeout=1).stdout
            keys = set()
            for line in ls.splitlines():
                m = re.search(r"id=(\d+)\s+\[slave\s+keyboard", line)
                if not m or "XTEST" in line:
                    continue
                st = subprocess.run(["xinput", "query-state", m[1]], text=True,
                                    capture_output=True, timeout=1).stdout
                keys |= {int(k) for k in re.findall(r"key\[(\d+)\]=down", st)}
            return keys
        except (OSError, subprocess.SubprocessError):
            return None

    def frame_of(self, xid):
        """The fvwm frame (child of the root) that contains a client."""
        root, parent = XID(), XID()
        kids, n = C.POINTER(XID)(), C.c_uint()
        while X.XQueryTree(self.d, xid, C.byref(root), C.byref(parent),
                           C.byref(kids), C.byref(n)):
            if kids:
                X.XFree(kids)
            if parent.value in (0, root.value):
                return xid
            xid = parent.value
        return xid

    def viewable(self, xid):
        """True if a window is on the screen, even behind others."""
        a = Attributes()
        return bool(X.XGetWindowAttributes(self.d, xid, C.byref(a))
                    and a.map_state == 2)

    def redirect(self, on):
        """Have the server keep whole-window contents, for previews."""
        if XCOMP and on != self.redirected:
            f = (XCOMP.XCompositeRedirectSubwindows if on
                 else XCOMP.XCompositeUnredirectSubwindows)
            f(self.d, self.root, 0)     # 0 = automatic
            X.XSync(self.d, 0)
            self.redirected = on
