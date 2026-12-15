"""Host-only R1 controls. These unit vectors grant no execution evidence."""
from pathlib import Path
import json
import subprocess
import sys
import unittest

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"tests"))
try:
    import source_audit as audit
    import run_neptune_gpu_proof as proof
finally:
    sys.path.pop(0)

def original(name):
    data=(ROOT/"verification/reports/up003-r1/20261212/legacy"/name).read_bytes()
    import hashlib
    assert hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()==audit.ORIGINALS[name]
    return json.loads(data)

class LegacyTests(unittest.TestCase):
    def test_illegal_legacy_reopen_and_new_base(self):
        def obj(commit, path):
            return json.loads((ROOT/"tests/up003-history"/commit/path).read_bytes())
        def edge(parent, child):
            state=obj(child,"verification/state.yaml")
            prev=obj(parent,"verification/state.yaml")
            self.assertEqual(state["transition"]["from"],prev["status"])
            return any(t["from"]==prev["status"] and t["to"]==state["status"] and
                       state["transition"]["authority"] in t["authorities"]
                       for t in obj(parent,".steward/verification-policy.yaml")["transitions"])
        self.assertFalse(edge("0ee004ae6d4b7caa96a666275c65f5412a8b6eee",
                              "ad0eb9c334ea01c811db438d72a032154782df3a"))
        parent="721a5e7504f2dfb5e5b9b7e131d57982b51d694c"
        policy=obj(parent,".steward/verification-policy.yaml")
        self.assertIn(dict(authorities=["BUILDER"],**{"from":"INDEPENDENT_REVIEW_PENDING","to":"BUILDING"}),
                      policy["transitions"])

    def test_legacy_inventory_does_not_cover_symlinks(self):
        old=original("license-manifest.json")["files"]
        entries={r["path"]:dict(mode="100644",sha256=r["sha256"]) for r in old}
        with self.assertRaisesRegex(ValueError,"FB-002"):
            audit.compare(entries,old)
        for k,v in audit.LINKS.items():
            entries[k]=dict(mode="120000",target=v)
        audit.compare(entries,old)
        for k in audit.LINKS:
            with self.subTest(path=k),self.assertRaises(ValueError):
                audit.compare({**entries,k:dict(mode="120000",target="changed")},old)

class Oracles(unittest.TestCase):
    def setUp(self):
        self.uuid="1"*32
        self.trace=("create_hr 00000000\ngpu "+self.uuid+" 4 10005 0000 1 1 13 id 0 cpu\n"
                    "decoder 2 8589934593 8589934594 ff004c2b green 1\nsubmitted 2\ncompleted 2\n"
                    "pixels 4096 pitch 300 mismatches 0\ndevice_refs 0\nteardown 3 3 1 result 0\n")

    def test_pitch_and_channel_oracle(self):
        self.assertEqual(proof.tight((proof.GREEN[:256]+b'x'*44)*64,300),proof.GREEN)
        for pitch in (0,255,300,1048577):
            with self.assertRaises(ValueError):
                proof.tight(proof.GREEN,pitch)
        for raw in (proof.GREEN[:-1],proof.RED,proof.BLUE,proof.GREEN[:-4]+proof.BLUE[:4]):
            with self.assertRaises(ValueError):
                proof.validate("green",self.trace,0,raw,self.uuid,2,True)

    def test_cpu_and_stale_identity(self):
        for epoch,diag,uuid in [(2,False,self.uuid),(1,True,self.uuid),(2,True,"f"*32)]:
            with self.assertRaises(ValueError):
                proof.validate("green",self.trace,0,proof.GREEN,uuid,epoch,diag)

    def test_missing_completion_or_cleanup(self):
        for marker in ["completed 2","submitted 2","decoder 2","device_refs 0","teardown 3"]:
            with self.assertRaises(ValueError):
                proof.validate("green",self.trace.replace(marker,""),0,proof.GREEN,self.uuid,2,True)

    def test_forged_negatives(self):
        for case,code in [("omit",32),("timeout",27),("missing",11),("wrong",14)]:
            with self.assertRaises(ValueError):
                proof.validate(case,self.trace.replace("result 0","result "+str(code)),
                               code,proof.GREEN,self.uuid,2,True)

    def test_lock_rejects_replaced_binary(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            base=Path(d).resolve()
            for f in proof.ARTIFACTS:
                (base/f).parent.mkdir(parents=True,exist_ok=True)
                (base/f).write_bytes(b"substitute")
            with self.assertRaisesRegex(ValueError,"unreviewed"):
                proof.subjects(base)
