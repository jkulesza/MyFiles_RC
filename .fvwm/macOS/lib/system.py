"""Sound, battery, brightness, network and Bluetooth, without extra packages."""
import glob
import os
import re
import shutil
import subprocess
import threading

from gi.repository import Gio, GLib


def run(*cmd, timeout=5):
    try:
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def background(work, done=None):
    """Run work() on a thread and pass its result to done() in the UI thread."""
    def body():
        r = work()
        if done:
            GLib.idle_add(lambda: done(r) and False)
    threading.Thread(target=body, daemon=True).start()


def spawn(cmd):
    """Start a shell command detached from the desktop shell."""
    try:
        subprocess.Popen(["sh", "-c", cmd], start_new_session=True,
                         cwd=os.path.expanduser("~"),
                         stdin=subprocess.DEVNULL)
    except OSError as e:
        print("MacShell:", e)


def read(path, default=""):
    try:
        with open(path) as f:
            return f.read().strip()
    except OSError:
        return default


# ---- sound
def volume():
    """(level 0..1, muted) or None when there is no sound server."""
    m = re.search(r"Volume: ([\d.]+)(.*)", run("wpctl", "get-volume",
                                                "@DEFAULT_AUDIO_SINK@"))
    if m:
        return min(1, float(m[1])), "MUTED" in m[2]
    m = re.search(r"\[(\d+)%\].*\[(on|off)\]", run("amixer", "get", "Master"))
    return (int(m[1]) / 100, m[2] == "off") if m else None


def set_volume(level=None, mute=None):
    wp = shutil.which("wpctl")
    if level is not None:
        level = max(0, min(1, level))
        run(*(("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{level:.3f}")
              if wp else ("amixer", "set", "Master", f"{level * 100:.0f}%")))
    if mute is not None:
        run(*(("wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", str(int(mute)))
              if wp else ("amixer", "set", "Master",
                          "mute" if mute else "unmute")))


# ---- screen brightness, through logind so no root is needed
def _backlight():
    dirs = sorted(glob.glob("/sys/class/backlight/*"),
                  key=lambda d: "acpi" in d)
    return dirs[0] if dirs else None


def brightness():
    d = _backlight()
    if not d:
        return None
    return int(read(d + "/brightness", "0")) / max(
        1, int(read(d + "/max_brightness", "1")))


def set_brightness(level):
    d = _backlight()
    if not d:
        return
    top = int(read(d + "/max_brightness", "1"))
    val = max(1, min(top, round(level * top)))
    try:
        Gio.bus_get_sync(Gio.BusType.SYSTEM).call_sync(
            "org.freedesktop.login1", "/org/freedesktop/login1/session/auto",
            "org.freedesktop.login1.Session", "SetBrightness",
            GLib.Variant("(ssu)", ("backlight", os.path.basename(d), val)),
            None, Gio.DBusCallFlags.NONE, 1000, None)
    except GLib.Error as e:
        print("MacShell: brightness:", e.message)


# ---- battery
def battery():
    """(percent, charging, on_ac) or None on a desktop machine."""
    for d in sorted(glob.glob("/sys/class/power_supply/*")):
        if read(d + "/type") == "Battery" and read(d + "/scope") != "Device":
            cap = read(d + "/capacity")
            if cap.isdigit():
                st = read(d + "/status")
                return int(cap), st == "Charging", st != "Discharging"
    return None


# ---- network
def network():
    """dict(kind=wifi|wired|off, name, signal, radio)."""
    radio = run("nmcli", "radio", "wifi").strip() == "enabled"
    r = dict(kind="off", name="", signal=0, radio=radio)
    for line in run("nmcli", "-t", "-f", "TYPE,STATE,CONNECTION",
                    "device").splitlines():
        kind, state, name = (line.split(":", 2) + ["", ""])[:3]
        if state.startswith("connected") and "external" not in state:
            if kind == "ethernet":
                return dict(r, kind="wired", name=name)
            if kind == "wifi":
                r.update(kind="wifi", name=name, signal=100)
    if r["kind"] == "wifi":
        for line in run("nmcli", "-t", "-f", "IN-USE,SIGNAL", "device",
                        "wifi", "list", "--rescan", "no").splitlines():
            if line.startswith("*:") and line[2:].isdigit():
                r["signal"] = int(line[2:])
    return r


def set_wifi(on):
    run("nmcli", "radio", "wifi", "on" if on else "off")


def bluetooth():
    """True/False for powered, or None when there is no adapter."""
    if not glob.glob("/sys/class/bluetooth/hci*"):
        return None
    return "Powered: yes" in run("bluetoothctl", "show", timeout=2)


def set_bluetooth(on):
    run("bluetoothctl", "power", "on" if on else "off", timeout=4)


# ---- About This Mac
def about():
    info = {}
    cpu = re.search(r"model name\s*: (.*)", read("/proc/cpuinfo"))
    info["Chip"] = re.sub(r"\((R|TM|tm|r)\)|CPU|@.*", "",
                          cpu[1]).strip() if cpu else os.uname().machine
    m = re.search(r"MemTotal:\s+(\d+)", read("/proc/meminfo"))
    if m:
        info["Memory"] = f"{round(int(m[1]) / 1048576)} GB"
    st = os.statvfs("/")
    info["Startup disk"] = (f"{st.f_bavail * st.f_frsize / 1e9:.0f} GB free of "
                            f"{st.f_blocks * st.f_frsize / 1e9:.0f} GB")
    osr = dict(re.findall(r'^(\w+)="?([^"\n]*)', read("/etc/os-release"),
                          re.M))
    info["System"] = osr.get("PRETTY_NAME", "Linux")
    info["Kernel"] = os.uname().release
    ver = re.search(r"fvwm3? ([\d.]+)", run("fvwm3", "--version"))
    info["Window manager"] = "FVWM " + (ver[1] if ver else "3")
    model = read("/sys/class/dmi/id/product_version")
    if not re.search(r"[A-Za-z]{3}", model) or "not" in model.lower():
        model = read("/sys/class/dmi/id/product_name", "This computer")
    return model or "This computer", info
