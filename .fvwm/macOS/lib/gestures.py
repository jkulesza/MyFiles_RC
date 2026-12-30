"""Trackpad gestures, read straight from the X server (XInput 2.4)."""
import ctypes as C
from ctypes.util import find_library

from gi.repository import Gdk, GLib

from xkeys import X, XID

SWIPE = 60          # how far the fingers travel before a swipe counts
PINCH, SPREAD = .80, 1.25

PINCH_BEGIN, PINCH_UPDATE, PINCH_END = 27, 28, 29
SWIPE_BEGIN, SWIPE_UPDATE, SWIPE_END = 30, 31, 32
MASTERS = 1         # XIAllMasterDevices
GENERIC = 35
HANDLER = C.CFUNCTYPE(C.c_int, C.c_void_p, C.c_void_p)
X.XSetErrorHandler.argtypes = [C.c_void_p]
X.XSetErrorHandler.restype = C.c_void_p


class Mask(C.Structure):
    _fields_ = [("deviceid", C.c_int), ("mask_len", C.c_int),
                ("mask", C.c_char_p)]


class Modifiers(C.Structure):
    _fields_ = [("modifiers", C.c_int), ("status", C.c_int)]


class Cookie(C.Structure):
    _fields_ = [("type", C.c_int), ("serial", C.c_ulong),
                ("send_event", C.c_int), ("display", C.c_void_p),
                ("extension", C.c_int), ("evtype", C.c_int),
                ("cookie", C.c_uint), ("data", C.c_void_p)]


class Event(C.Union):
    _fields_ = [("type", C.c_int), ("cookie", Cookie), ("pad", C.c_long * 24)]


class Gesture(C.Structure):
    """The start shared by XIGestureSwipeEvent and XIGesturePinchEvent."""
    _fields_ = [("type", C.c_int), ("serial", C.c_ulong),
                ("send_event", C.c_int), ("display", C.c_void_p),
                ("extension", C.c_int), ("evtype", C.c_int),
                ("time", C.c_ulong), ("deviceid", C.c_int),
                ("sourceid", C.c_int), ("fingers", C.c_int),
                ("root", XID), ("event", XID), ("child", XID)] + [
        (n, C.c_double) for n in (
            "root_x", "root_y", "event_x", "event_y", "dx", "dy",
            "raw_dx", "raw_dy")]


class Pinch(Gesture):
    _fields_ = [("scale", C.c_double), ("angle", C.c_double)]


def mask(*events):
    bits = bytearray(5)
    for e in events:
        bits[e >> 3] |= 1 << (e & 7)
    return Mask(MASTERS, len(bits), bytes(bits))


class Recognizer:
    """Turns a stream of gesture events into at most one action each."""

    def __init__(self, act):
        self.act = act
        self.x = self.y = 0
        self.done = True

    def feed(self, kind, fingers, dx=0, dy=0, scale=1):
        if kind in (SWIPE_BEGIN, PINCH_BEGIN):
            self.x = self.y = 0
            self.done = fingers < 3     # two fingers belong to the program
        elif self.done:
            return
        elif kind == SWIPE_UPDATE:
            self.x += dx
            self.y += dy
            if max(abs(self.x), abs(self.y)) >= SWIPE:
                self.done = True
                if abs(self.x) > abs(self.y):
                    self.act("left" if self.x < 0 else "right")
                else:
                    self.act("up" if self.y < 0 else "down")
        elif kind == PINCH_UPDATE:
            if scale <= PINCH or scale >= SPREAD:
                self.done = True
                self.act("pinch" if scale < 1 else "spread")
        else:
            self.done = True


class Gestures:
    def __init__(self, act):
        """act(name) gets left, right, up, down, pinch or spread."""
        self.see = Recognizer(act)
        self.swipes = self.pinches = False
        self.tries = 0
        try:
            xi = C.CDLL(find_library("Xi") or "libXi.so.6")
            grab = xi.XIGrabSwipeGestureBegin
        except (OSError, AttributeError):
            return
        P = C.c_void_p
        X.XQueryExtension.argtypes = [P, C.c_char_p] + [P] * 3
        X.XPending.argtypes = X.XConnectionNumber.argtypes = [P]
        X.XNextEvent.argtypes = X.XGetEventData.argtypes = [P, P]
        X.XFreeEventData.argtypes = [P, P]
        X.XFreeEventData.restype = None
        xi.XIQueryVersion.argtypes = [P] * 3
        xi.XISelectEvents.argtypes = [P, XID, P, C.c_int]
        grab.argtypes = [P, C.c_int, XID, C.c_int, C.c_int, C.c_int, P,
                         C.c_int, P]
        self.d = d = X.XOpenDisplay(None)
        if not d:
            return
        op, a, b = C.c_int(), C.c_int(), C.c_int()
        major, minor = C.c_int(2), C.c_int(4)
        if (not X.XQueryExtension(d, b"XInputExtension", C.byref(op),
                                  C.byref(a), C.byref(b))
                or xi.XIQueryVersion(d, C.byref(major), C.byref(minor))
                or (major.value, minor.value) < (2, 4)):
            return
        self.opcode, self.xi = op.value, xi
        GLib.io_add_watch(X.XConnectionNumber(d), GLib.PRIORITY_DEFAULT,
                          GLib.IO_IN, self._read)
        if self._claim():
            GLib.timeout_add(500, self._claim)

    def _claim(self):
        """Ask for the gestures; returns True if it is worth asking again.

        Only one program can have them, and after a reload that may still be
        the previous copy of this one.
        """
        d, xi, root = self.d, self.xi, X.XDefaultRootWindow(self.d)
        # Swipes are taken wherever the pointer is.  Pinches are only watched,
        # so programs that zoom with two fingers still get them.
        swipe = mask(SWIPE_BEGIN, SWIPE_UPDATE, SWIPE_END)
        any_mod = Modifiers(-(1 << 31), 0)      # XIAnyModifier
        if not self.swipes:
            self.swipes = not xi.XIGrabSwipeGestureBegin(
                d, MASTERS, root, 1, 1, 0, C.byref(swipe), 1,
                C.byref(any_mod))
        pinch = mask(PINCH_BEGIN, PINCH_UPDATE, PINCH_END)
        if not self.pinches:
            errors = []         # the usual X error handler would end us
            caught = HANDLER(lambda _d, _e: errors.append(1) or 0)
            old = X.XSetErrorHandler(C.cast(caught, C.c_void_p))
            xi.XISelectEvents(d, root, C.byref(pinch), 1)
            X.XSync(d, 0)
            X.XSetErrorHandler(old)
            self.pinches = not errors
        self._read()
        if self.swipes and self.pinches:
            return False
        self.tries += 1
        if self.tries == 20:
            print("MacShell: another program has the trackpad gestures")
        return self.tries < 20

    def from_gtk(self, e):
        """The same gestures, when a panel of ours has taken the pointer."""
        swipe = e.type == Gdk.EventType.TOUCHPAD_SWIPE
        g = e.touchpad_swipe if swipe else e.touchpad_pinch
        phase = Gdk.TouchpadGesturePhase
        kind = {phase.BEGIN: PINCH_BEGIN, phase.UPDATE: PINCH_UPDATE}.get(
            g.phase, PINCH_END) + (SWIPE_BEGIN - PINCH_BEGIN if swipe else 0)
        if swipe:
            self.see.feed(kind, g.n_fingers, g.dx, g.dy)
        else:
            self.see.feed(kind, g.n_fingers, scale=g.scale)

    def _read(self, *_a):
        ev = Event()
        while X.XPending(self.d):
            X.XNextEvent(self.d, C.byref(ev))
            k = ev.cookie
            if (ev.type != GENERIC or k.extension != self.opcode
                    or not X.XGetEventData(self.d, C.byref(ev))):
                continue
            try:
                if PINCH_BEGIN <= k.evtype <= PINCH_END:
                    g = C.cast(k.data, C.POINTER(Pinch))[0]
                    self.see.feed(k.evtype, g.fingers, scale=g.scale)
                elif SWIPE_BEGIN <= k.evtype <= SWIPE_END:
                    g = C.cast(k.data, C.POINTER(Gesture))[0]
                    self.see.feed(k.evtype, g.fingers, g.raw_dx, g.raw_dy)
            finally:
                X.XFreeEventData(self.d, C.byref(ev))
        return True
