"""Exercise client upload through the actual Neptune Draw and readback."""
from pathlib import Path
import math
import os
import struct
from concurrent.futures import ThreadPoolExecutor
import sys
import time
import unittest

from demo import DEVICE, launch
from envelope import IMAGE, UPLOAD_DRAW, ProtocolError, check_result, request
from sg_pipe import send

BASE, LIB, OUT = (Path(arg).absolute() for arg in sys.argv[1:])
OUT.mkdir(mode=0o700)
VERTICES = struct.pack("<6f", -1, -1, -1, 3, 3, -1)
BLUE = bytes.fromhex("0000ffff") * 4096


def pattern(seed):
    return bytes(c for y in range(64) for x in range(64)
                 for c in ((4*x+seed)%256, (4*y+2*seed)%256,
                           (x*7+y*13+3*seed)%256, (x+y+seed)%256))


class Draw(unittest.TestCase):
    def start(self, tag, offer=31):
        folder = OUT / (self._testMethodName + "-" + tag)
        folder.mkdir()
        c = launch(BASE, LIB, folder)
        self.addCleanup(c.stop)
        s, opened = c.call("open", offer, 7, DEVICE)
        self.assertEqual(s, 0)
        self.assertEqual(opened[2], offer)
        tex = (*opened[:2], 1)
        self.assertEqual(c.call("create", *tex, 64, 64), (0, ()))
        return c, tex, folder

    def call_upload(self, c, tex, generation, draw=1, seed=3, vertices=VERTICES):
        return c.call("upload_draw", *tex, generation, *IMAGE, draw, vertices, pattern(seed))

    def test_reject_padded_or_truncated_payload(self):
        for vertices, pixels in [(bytes(n), pattern(3)) for n in (0, 23, 25)] + [
                (VERTICES, bytes(n)) for n in (0, 16383, 16385)]:
            with self.assertRaises(ProtocolError):
                request("upload_draw", 1, (1, 1, 1, 0, *IMAGE, 1, vertices, pixels))

    def test_version_skew(self):
        check_result("open", (31, 7, DEVICE), 0, (1, 1, 15))
        with self.assertRaises(ProtocolError):
            check_result("open", (31, 23, DEVICE), 0, (1, 1, 15))
        with self.assertRaises(ProtocolError):
            check_result("open", (15, 7, DEVICE), 0, (1, 1, 31))

    def test_roundtrip(self):
        c, tex, folder = self.start("first")
        for generation, draw, seed in [(0, 0, 3), (1, 1, 3), (2, 1, 17)]:
            status, result = self.call_upload(c, tex, generation, draw, seed)
            self.assertEqual((status, result), (0, (generation+1,)))
            self.assertEqual(self.call_upload(c, tex, generation+1), (40, ()))
            s, packed = c.call("read", *tex, *result)
            self.assertEqual(s, 0)
            self.assertEqual(packed[:4], IMAGE)
            expected = pattern(seed) if draw else BLUE
            self.assertEqual(packed[4], expected)
            (folder/f"frame-{generation}.rgba").write_bytes(packed[4])
            self.assertEqual(self.call_upload(c, tex, generation), (47, ()))
        self.assertEqual(c.call("release", *tex), (0, ()))
        self.assertEqual(c.call("close", *tex[:2]), (0, ()))
        self.assertEqual(c.stop(), 0)
        log = (folder/"host.log").read_text().splitlines()
        self.assertEqual(log.count("decoder_draw 1"), 2)
        self.assertEqual(log.count("upload_draw omitted"), 1)
        self.assertEqual(log.count("completed 1"), 3)
        self.assertIn("device_refs 0", log)
        self.assertIn("decoder_empty 1", log)
        second, new_tex, _ = self.start("restart")
        self.assertNotEqual(tex[0], new_tex[0])
        self.assertEqual(self.call_upload(second, tex, 0), (41, ()))
        self.assertEqual(second.call("read", *tex, 1), (41, ()))
        self.assertEqual(second.call("close", *new_tex[:2]), (0, ()))

    def test_admission(self):
        c, tex, folder = self.start("native")
        bad = struct.pack("<6f", math.nan, -1, -1, 3, 3, -1)
        self.assertEqual(self.call_upload(c, tex, 0, vertices=bad), (46, ()))
        for layout in [(65,64,1,256), (64,64,2,256), (64,64,1,260)]:
            with self.assertRaises(ProtocolError):
                c.call("upload_draw", *tex, 0, *layout, 1, VERTICES, pattern(3))
        self.assertEqual(self.call_upload(c, tex, 0, draw=0), (0, (1,)))
        self.assertEqual(c.call("cancel", *tex, 1), (0, ()))
        self.assertEqual(c.call("close", *tex[:2]), (0, ()))
        self.assertEqual(c.stop(), 0)
        self.assertNotIn("decoder_draw", (folder/"host.log").read_text())
        old, old_tex, _ = self.start("no-extension", offer=15)
        with self.assertRaises(ProtocolError):
            self.call_upload(old, old_tex, 0)
        self.assertEqual(old.call("close", *old_tex[:2]), (0, ()))

    def test_concurrent_uploads(self):
        c, tex, _ = self.start("race")
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(lambda seed: self.call_upload(c, tex, 0, seed=seed), (3,17)))
        self.assertEqual(sorted(status for status,_ in replies), [0,40])
        accepted_seed = 3 if replies[0][0] == 0 else 17
        self.assertEqual(c.call("read", *tex, 1)[1][4], pattern(accepted_seed))
        self.assertEqual(c.call("close", *tex[:2]), (0, ()))

    def test_incomplete_or_duplicate_frame(self):
        self.assertEqual(UPLOAD_DRAW, 16)
        for tag in ("short", "duplicate"):
            c, tex, folder = self.start(tag)
            seq = c.seq
            packet = request("upload_draw", seq, (*tex, 0, *IMAGE, 1, VERTICES, pattern(3)))
            if tag == "duplicate":
                self.assertEqual(self.call_upload(c, tex, 0), (0, (1,)))
            try:
                send(c.tx, packet[:-23] if tag == "short" else packet, time.monotonic()+3)
            except BrokenPipeError:
                self.assertEqual(tag, "duplicate")
            c.process.stdin.close()
            self.assertEqual(c.process.wait(timeout=13), 2)
            log = (folder/"host.log").read_text().splitlines()
            self.assertEqual(log.count("decoder_draw 1"), int(tag == "duplicate"))
            self.assertIn("device_refs 0", log)


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]], verbosity=2)
