"""Minimal Python side of the fvwm3 module protocol."""
import os
import struct
import sys

L = struct.calcsize("l")
M_STRING = 1 << 22
START = 0xffffffff


class Fvwm:
    """Talks to fvwm over the pipe descriptors it passes on the command line."""

    def __init__(self):
        if len(sys.argv) < 6:
            sys.exit("This is an fvwm module; start it with: Module "
                     + os.path.basename(sys.argv[0]))
        self.out, self.fd = int(sys.argv[1]), int(sys.argv[2])
        self.buf = b""

    def ready(self, mask=M_STRING):
        self.send(f"SET_MASK {mask}")
        self.send("SET_SYNC_MASK 0")
        self.send("NOP FINISHED STARTUP")

    def send(self, command, window=0):
        b = command.encode()
        try:
            os.write(self.out, struct.pack("Ll", window, len(b)) + b
                     + struct.pack("l", 1))
        except BrokenPipeError:
            sys.exit(0)

    def strings(self):
        """Read what is available; return text messages, or None at EOF."""
        data = os.read(self.fd, 65536)
        if not data:
            return None
        self.buf += data
        found = []
        while len(self.buf) >= 4 * L:
            start, kind, size, _ = struct.unpack("4L", self.buf[:4 * L])
            if start != START:
                sys.exit("MacShell: lost sync with fvwm")
            if len(self.buf) < size * L:
                break
            body, self.buf = self.buf[4 * L:size * L], self.buf[size * L:]
            if kind == M_STRING:
                found.append(body[3 * L:].split(b"\0")[0].decode(
                    "utf-8", "replace").strip())
        return found
