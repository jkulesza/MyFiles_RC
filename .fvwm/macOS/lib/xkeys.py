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
X.XInternAtom.argtypes = [C.c_void_p, C.c_char_p, C.c_int]
X.XInternAtom.restype = XID
X.XGetWindowProperty.argtypes = [
    C.c_void_p, XID, XID, C.c_long, C.c_long, C.c_int, XID] + [C.c_void_p] * 5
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
        self.wm_state = X.XInternAtom(self.d, b"WM_STATE", 0)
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

    def iconic(self, xid):
        """True if a window is minimised, according to ICCCM WM_STATE.

        fvwm drops the newer _NET_WM_STATE_HIDDEN hint when it restarts, so
        that hint (which Wnck relies on) is not enough.
        """
        t, f, n, left = XID(), C.c_int(), C.c_ulong(), C.c_ulong()
        data = C.c_void_p()
        X.XGetWindowProperty(self.d, xid, self.wm_state, 0, 1, 0, 0,
                             C.byref(t), C.byref(f), C.byref(n), C.byref(left),
                             C.byref(data))
        if not data:
            return False
        state = C.cast(data, C.POINTER(C.c_long))[0] if n.value else 0
        X.XFree(data)
        return state == 3

    def redirect(self, on):
        """Have the server keep whole-window contents, for previews."""
        if XCOMP and on != self.redirected:
            f = (XCOMP.XCompositeRedirectSubwindows if on
                 else XCOMP.XCompositeUnredirectSubwindows)
            f(self.d, self.root, 0)     # 0 = automatic
            X.XSync(self.d, 0)
            self.redirected = on
