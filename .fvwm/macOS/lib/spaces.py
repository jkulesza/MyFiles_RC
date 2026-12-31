"""One desktop, plus a Space of its own for each full-screen window.

fvwm's desk 0 is the desktop.  A window that goes full screen, by the green
button or by itself, moves to a free desk after the others; the desk is dropped
once the window leaves full screen, is minimised or closes.  Desk numbers can
have gaps, so go from one to the next with step(), not by adding one.
"""
from gi.repository import Wnck


def desk(win):
    ws = win.get_workspace()
    return ws.get_number() if ws else None


class Spaces:
    def __init__(self, shell):
        self.shell = shell
        self.owner = {}         # desk -> id of its full-screen window
        self.ready = False      # until we know which windows are minimised

    def all(self):
        """Desk numbers from left to right."""
        return [0] + sorted(self.owner)

    def window(self, number):
        """The full-screen window a desk is for, or None."""
        xid = self.owner.get(number)
        return Wnck.Window.get(xid) if xid else None

    def step(self, n):
        desks, now = self.all(), self.shell.space()
        i = desks.index(now) if now in desks else 0
        self.nth(max(0, min(len(desks) - 1, i + n)))

    def nth(self, i):
        desks = self.all()
        if 0 <= i < len(desks) and desks[i] != self.shell.space():
            self.go(desks[i])

    def go(self, number, win=None):
        """Go to a desk.  A window given here comes along.

        It is made sticky for the trip: moving it first would unmap and map it
        within milliseconds, after which picom sometimes no longer draws it.
        """
        sh = self.shell
        if number != sh.space():
            sh.thumbs.leaving()
        if win:
            sh.fv.send("StickAcrossDesks on", win.get_xid())
        sh.fv.send(f"GotoDesk 0 {number}")
        if win:
            sh.fv.send("StickAcrossDesks off", win.get_xid())
        win = win or self.window(number) or next(iter(sh.stacked(number)), None)
        if win:
            sh.fv.send("Focus", win.get_xid())
        sh.thumbs.soon()

    def sync(self):
        """Put every window where it belongs.  Safe to repeat at any time."""
        if not self.ready:
            return
        sh, now, go = self.shell, self.shell.space(), None
        wins = [w for w in sh.screen.get_windows() if sh.apps.wanted(w)]
        full = {w.get_xid(): w for w in wins
                if w.is_fullscreen() and not sh.minimized(w)}
        self.owner = {d: x for d, x in self.owner.items() if x in full}
        for xid, w in full.items():
            if xid not in self.owner.values():
                d = desk(w)
                if not d or d in self.owner:
                    d = max(self.owner, default=0) + 1
                self.owner[d] = xid
                if desk(w) == now or w.is_active():
                    go = d, w
        home = {x: d for d, x in self.owner.items()}
        for w in wins:
            xid, have = w.get_xid(), desk(w)
            if w.is_pinned():
                if xid not in full:
                    continue
                sh.fv.send("Stick off", xid)
                have = None
            want = self.place(w, have, home)
            if have != want:
                if have == now and not want and not go \
                        and not sh.minimized(w):
                    go = 0, w           # follow it back to the desktop
                if not go or go[1] != w:
                    sh.fv.send(f"MoveToDesk 0 {want}", xid)
        if not go and now and now not in self.owner:
            go = 0, None
        if go:
            self.go(*go)

    @staticmethod
    def place(w, have, home):
        if w.get_xid() in home:
            return home[w.get_xid()]
        parent = w.get_transient()
        if parent:              # dialogs stay with their window
            return home.get(parent.get_xid(), 0)
        if (w.get_window_type() != Wnck.WindowType.NORMAL
                and have in home.values()):
            return have
        return 0
