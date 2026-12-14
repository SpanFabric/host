"""Real process regressions and independently specified wire examples. Run as script."""
from pathlib import Path
import os
import signal
import struct
import subprocess
import sys
import time
import unittest

from demo import DEVICE, launch
from envelope import (ProtocolError, parse_header, request, unpack_request,
                      unpack_response, HEADER)
from sg_pipe import receive, send

BASE, LIB, OUT = [Path(p).absolute() for p in sys.argv[1:]]
OUT.mkdir(mode=0o700)
# Literal v1 packets, independently assembled from the field table.
OPEN = bytes.fromhex("53474950 01000001 00000001 00000018 0000000f 00000007 "
                     "6d65736132352e322e382d3075627500")
OPENED = bytes.fromhex("53474950 01000101 00000001 00000029 00 0000000f 00000007 "
                       "6d65736132352e322e382d3075627500 1122334455667788 00000001 0000000f")
SUBMIT = bytes.fromhex("53474950 01000003 00000003 00000019 "
                       "1122334455667788 00000001 00000001 0000000000000000 01")
ACCEPTED = bytes.fromhex("53474950 01000103 00000003 00000022 00 "
                         "1122334455667788 00000001 00000001 0000000000000000 01 "
                         "0000000000000001")
S = (0x1122334455667788, 1)
ARGS = (15, 7, DEVICE)


def mutate(b, offset, value):
    return b[:offset]+bytes([value])+b[offset+1:]


class Vectors(unittest.TestCase):
    def test_bad_reply_pipe(self):
        from client import Client
        for bad in [OPENED[:-1], mutate(OPENED,11,2), mutate(OPENED,4,0),
                    mutate(OPENED,15,25), mutate(OPENED,20,14), OPENED[:-1]+b"\x07"]:
            script = "import sys;sys.stdin.buffer.read(40);sys.stdout.buffer.write("+repr(bad)+")"
            c = Client([sys.executable,"-IB","-c",script],{},subprocess.DEVNULL)
            self.addCleanup(c.stop)
            with self.assertRaises((ProtocolError,EOFError)):
                c.call("open", *ARGS)
            self.assertTrue(c.dead)
            self.assertIsNone(c.session)

    def test_examples(self):
        for name, n, args, req, reply, fields in [
                ("open", 1, ARGS, OPEN, OPENED, (*S,15)),
                ("submit", 3, (*S,1,0,1), SUBMIT, ACCEPTED, (1,))]:
            self.assertEqual(request(name, n, args), req)
            self.assertEqual(parse_header(req[:16], n), (name, len(req)-16))
            self.assertEqual(unpack_request(name, req[16:]), args)
            self.assertEqual(parse_header(reply[:16], n, name), (name, len(reply)-16))
            self.assertEqual(unpack_response(name, args, reply[16:]), (0, fields))

    def test_header_mutations(self):
        for frame, expected in [(OPEN, None), (OPENED, "open")]:
            for i in range(16):
                for bit in range(8):
                    head = mutate(frame[:16],i,frame[i]^(1<<bit))
                    # An OPEN and a CANCEL have equal body lengths.
                    if expected is None and (i,bit)==(7,2):
                        self.assertEqual(parse_header(head,1), ("cancel",24))
                    else:
                        with self.assertRaises(ProtocolError):
                            parse_header(head,1,expected)

    def test_malformed_answers(self):
        for body in [OPENED[16:-1], OPENED[16:]+b"\0", mutate(OPENED[16:],0,255),
                     mutate(OPENED[16:],0,40), mutate(OPENED[16:],4,14),
                     OPENED[16:-16]+bytes(16), OPENED[16:-1]+b"\x07"]:
            with self.assertRaises(ProtocolError):
                unpack_response("open", ARGS, body)
        args = (*S,1,0,1)
        for pos in range(len(ACCEPTED)-16):
            with self.assertRaises(ProtocolError):
                unpack_response("submit", args, mutate(ACCEPTED[16:],pos,ACCEPTED[16+pos]^1))
        ticket = (*S,1,1)
        read = bytes.fromhex("00 1122334455667788 00000001 00000001 0000000000000001 "
                             "0040 0040 01 0100")+bytes(16384)
        self.assertEqual(unpack_response("read", ticket, read)[1][:4], (64,64,1,256))
        for bad in [read[:-1], read+b"x", *[mutate(read,i,read[i]^1) for i in range(32)]]:
            with self.assertRaises(ProtocolError):
                unpack_response("read", ticket, bad)


class Processes(unittest.TestCase):
    def start(self, tag="run"):
        here = OUT/self._testMethodName/tag
        here.mkdir(parents=True)
        self.log = here/"host.log"
        self.c = launch(BASE, LIB, here)
        self.addCleanup(self.c.stop)
        self.p = self.c.process

    def opened(self, caps=15):
        status, opened = self.c.call("open", caps, 7, DEVICE)
        self.assertEqual(status,0)
        self.assertEqual(opened[2], caps & 15)
        self.s = opened[:2]
        self.t = (*self.s,1)
        self.assertEqual(self.c.call("create",*self.t,64,64), (0,()))

    def abort(self, data, eof=False):
        send(self.c.tx, data, time.monotonic()+2)
        if eof:
            self.p.stdin.close()
        self.assertEqual(self.p.wait(timeout=12),2)
        self.assertEqual(os.read(self.c.rx, 1), b"")
        return self.log.read_text()

    def test_preopen(self):
        for i,bad in enumerate([mutate(OPEN,4,2), mutate(OPEN,5,1), mutate(OPEN,6,1),
                                mutate(OPEN,7,9), mutate(OPEN,7,5), mutate(OPEN,11,2), OPEN[:12]+b"\xff"*4,
                                mutate(OPEN,15,0), mutate(OPEN,20,128), mutate(OPEN,23,31),
                                mutate(OPEN,19,3), OPEN[:7], OPEN[:-1]]):
            self.start(str(i))
            self.assertNotIn("create_hr", self.abort(bad,True))

    def test_fragment_and_batch(self):
        self.start()
        for b in OPEN:
            send(self.c.tx, bytes([b]), time.monotonic()+2)
            time.sleep(.002)
        _,body = receive(self.c.rx,1,time.monotonic()+10,"open")
        s = unpack_response("open",ARGS,body)[1][:2]
        t = (*s,1)
        calls = [("create",(*t,64,64)),("submit",(*t,0,1)),("read",(*t,1)),
                 ("release",t),("close",s)]
        send(self.c.tx,b"".join(request(op,n,a) for n,(op,a) in enumerate(calls,2)),
             time.monotonic()+2)
        for n,(op,a) in enumerate(calls,2):
            _,body = receive(self.c.rx,n,time.monotonic()+12,op)
            status,result = unpack_response(op,a,body)
            self.assertEqual(status,0)
            if op=="read":
                self.assertEqual(result[-1], b"\xff\0\0\xff"*4096)
        self.assertEqual(self.c.stop(),0)

    def test_duplicate_after_mutation(self):
        for color in (0,1):
            self.start(str(color))
            self.opened()
            self.assertEqual(self.c.call("submit", *self.t,0,0), (0,(1,)))
            log = self.abort(request("submit",3,(*self.t,0,color)))
            self.assertEqual(log.count("decoder "),1)
            self.assertIn("cleanup cancel 0", log)
            self.assertIn("device_refs 0", log)

    def test_live_malformed(self):
        for i in range(6):
            self.start(str(i))
            self.opened(7)
            packet = request("submit",3,(*self.t,0,0))
            bad = [packet[:-1]+b"\xff",mutate(packet,7,99),mutate(packet,11,4),
                   request("cancel",3,(*self.t,1)), packet[:-3],
                   request("create",3,(*self.s,2,64,64))[:-4]+b"\xff"*4][i]
            log = self.abort(bad,True)
            self.assertIn("device_refs 0",log)
            self.assertNotIn("decoder ",log)
            self.assertNotIn("released 2",log)

    def test_deadline_inside_frame(self):
        self.start()
        self.opened()
        log = self.abort(b"SGIP")
        self.assertIn("TimeoutError",log)
        self.assertIn("device_refs 0",log)

    def test_slow_reader(self):
        import fcntl
        self.start()
        fcntl.fcntl(self.c.rx, fcntl.F_SETPIPE_SZ, 4096)
        self.opened()
        self.c.call("submit",*self.t,0,0)
        send(self.c.tx,request("read",4,(*self.t,1)), time.monotonic()+2)
        self.assertEqual(self.p.wait(timeout=12),2)
        self.assertIn("TimeoutError",self.log.read_text())
        self.assertIn("device_refs 0",self.log.read_text())
        with self.assertRaises(EOFError):
            receive(self.c.rx,4,time.monotonic()+2,"read")

    def test_response_lost(self):
        self.start()
        self.opened()
        self.p.stdout.close()
        send(self.c.tx,request("submit",3,(*self.t,0,0)),time.monotonic()+2)
        self.assertEqual(self.p.wait(timeout=12),2)
        log = self.log.read_text()
        self.assertIn("BrokenPipeError",log)
        self.assertIn("cleanup cancel 0",log)
        self.assertEqual(log.count("decoder "),1)
        self.assertIn("device_refs 0", log)

    def test_client_loss(self):
        self.start()
        self.opened()
        self.c.call("submit",*self.t,0,1)
        self.p.stdin.close()
        self.p.stdout.close()
        self.assertEqual(self.p.wait(timeout=12),2)
        log = self.log.read_text()
        self.assertIn("cleanup cancel 0",log)
        self.assertIn("device_refs 0",log)

    def test_host_crash(self):
        self.start()
        self.opened()
        self.c.call("submit",*self.t,0,0)
        self.p.kill()
        self.assertEqual(self.p.wait(timeout=3),-signal.SIGKILL)
        with self.assertRaises((BrokenPipeError,EOFError)):
            self.c.call("read",*self.t,1)
        with self.assertRaises(ProtocolError):
            self.c.call("submit",*self.t,0,0)

    def test_reopen_and_constraints(self):
        self.start()
        self.opened(0x80000007)
        self.assertEqual(self.c.call("open", *ARGS)[0],40)
        self.assertEqual(self.c.call("create", *self.t,64,64)[0],44)
        self.assertEqual(self.c.call("create", *self.s,2,64,64)[0],0)
        self.assertEqual(self.c.call("create", *self.s,3,64,64)[0],45)
        self.assertEqual(self.c.call("submit", *self.t,1,1)[0],47)
        self.assertEqual(self.c.call("submit", *self.s,42,0,1)[0],42)
        self.assertEqual(self.c.call("submit", self.s[0]^2,self.s[1],1,0,1)[0],41)
        old = self.s
        self.assertEqual(self.c.call("close", *old)[0],0)
        self.opened()
        self.assertGreater(self.s[1],old[1])
        self.assertEqual(self.c.call("close", *old)[0],41)
        self.assertEqual(self.c.call("close", *self.s)[0],0)
        self.assertEqual(self.c.stop(),0)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
