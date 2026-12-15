"""One child per private channel. stdout is redirected before loading Neptune."""
import ctypes as c
import os
from pathlib import Path
import signal
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"platform/local"))
from envelope import CAPS, IMAGE, UPLOAD_DRAW, require, response, unpack_request
from sg_pipe import receive, send

U, Q, B = c.c_uint32, c.c_uint64, c.c_uint8
P = c.POINTER


class Backend:
    def __init__(self, library):
        self.lib = c.CDLL(library, mode=c.RTLD_GLOBAL)
        self.lib.sg_open.argtypes = [c.c_char_p, P(Q), P(U)]
        self.lib.sg_create.argtypes = [Q, U, U, U, U]
        self.lib.sg_submit.argtypes = [Q, U, U, Q, B, P(Q)]
        self.lib.sg_upload_draw.argtypes = [Q, U, U, Q, U, U, U, U, B, P(B), P(B), P(Q)]
        self.lib.sg_read.argtypes = [Q, U, U, Q, P(B)]
        self.lib.sg_cancel.argtypes = [Q, U, U, Q]
        self.lib.sg_release.argtypes = [Q, U, U]
        self.lib.sg_close.argtypes = [Q, U]
        self.session = self.pending = None
        self.caps = 0

    def execute(self, name, args):
        if name == "open":
            if self.session:
                return 40, ()
            allowed, _, device = args
            nonce, epoch = Q(), U()
            status = self.lib.sg_open(device.hex().encode(), nonce, epoch)
            if status:
                return status, ()
            self.session = (nonce.value, epoch.value)
            self.caps = allowed & CAPS
            return 0, (*self.session, self.caps)
        require(self.session, "open required")
        if name == "cancel":
            require(self.caps & 8, "cancel not negotiated")
        if name in ("submit", "upload_draw"):
            generation = Q()
            if name == "upload_draw":
                require(self.caps & UPLOAD_DRAW, "upload_draw not negotiated")
                vertices = (B*24).from_buffer_copy(args[-2])
                pixels = (B*16384).from_buffer_copy(args[-1])
                status = self.lib.sg_upload_draw(*args[:-2], vertices, pixels, generation)
            else:
                status = self.lib.sg_submit(*args, generation)
            if status:
                return status, ()
            self.pending = (*args[:3], generation.value)
            return 0, (generation.value,)
        if name in ("read", "cancel"):
            if name == "read":
                pixels = (B*16384)()
                status = self.lib.sg_read(*args, pixels)
            else:
                status = self.lib.sg_cancel(*args)
            if args == self.pending:
                self.pending = None  # exact ticket consumed, including poisoned finish
            if name == "read" and not status:
                return 0, (*IMAGE, bytes(pixels))
            return status, ()
        status = getattr(self.lib, "sg_"+name)(*args)
        if name == "close" and status in (0, 50):
            self.session = None
        return status, ()

    def shutdown(self):
        if self.pending:
            print("cleanup cancel", self.lib.sg_cancel(*self.pending), file=sys.stderr)
        if self.session:
            print("cleanup close", self.lib.sg_close(*self.session), file=sys.stderr)


def serve(library):
    output = os.dup(1)
    os.dup2(2, 1)
    os.set_blocking(output, False)
    os.set_blocking(0, False)
    # Backstop survives parent death, including a stuck native call.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.alarm(35)
    backend = Backend(library)
    number = 1
    try:
        while True:
            signal.alarm(35)
            message = receive(0, number, time.monotonic()+5)
            if message is None:
                require(not backend.session, "EOF with live session")
                return
            name, body = message
            args = unpack_request(name, body)
            status, result = backend.execute(name, args)
            print("request", number, name, status, file=sys.stderr)
            packet = response(name, number, body, args, status, result)
            send(output, packet, time.monotonic()+3)
            if status in (21,25,26,28,29,30,49,50):
                raise RuntimeError("retired backend")
            number += 1
    finally:
        signal.alarm(13)
        backend.shutdown()
        os.close(output)


if __name__ == "__main__":
    try:
        serve(sys.argv[1])
    except Exception as error:
        print("channel aborted", type(error).__name__, error, file=sys.stderr)
        sys.exit(2)
