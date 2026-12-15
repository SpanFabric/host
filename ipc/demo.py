"""Launch and verify the two-process path on the pinned local software fixture."""
from pathlib import Path
import os
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(ROOT/"platform/local"), str(HERE.parent/"tests")]
from client import Client
from envelope import require
import run_neptune_gpu_proof as proof

UUID = "6d65736132352e322e382d3075627500"
DEVICE = bytes.fromhex(UUID)
ICD = Path("/usr/share/vulkan/icd.d/lvp_icd.json")
LOCK = "6d83b4fcc17f62c67dd36a038046572c0df6fd3216de6e80c4780d5048a1f6bb"


def launch(base, library, folder):
    require(proof.file_hash(library) == LOCK, "IPC binary drift")
    cfg = proof.config(base, ICD, UUID, "cpu", "")
    env = proof.environment(base, folder, cfg, "ipc")
    env.pop("LD_DEBUG")
    cmd = [sys.executable, "-IB", str(HERE/"worker.py"), str(library)]
    with (folder/"host.log").open("xb") as log:
        return Client(cmd, env, log)


def run(base, library, folder, old=None):
    folder.mkdir(mode=0o700)
    client = launch(base, library, folder)
    trace = []

    def call(name, *args, want=0):
        seq = client.seq
        status, result = client.call(name, *args)
        trace.append([seq, name, status, [x.hex() if isinstance(x, bytes) else x for x in args],
                      list(result[:4])])
        require(status == want, (name, status, want))
        return result

    try:
        session = call("open", 0x8000000f, 7, DEVICE)[:2]
        tex = (*session, 1)
        call("create", *tex, 64, 64)
        if old:
            require(old[0] != session[0], "reused incarnation")
            call("submit", *old, 0, 0, want=41)
            call("read", *old, 1, want=41)
            call("release", *old, want=41)
        for g, color, label, expected in [(0,2,"blue",proof.BLUE), (1,0,"green",proof.GREEN),
                                          (2,1,"red",proof.RED)]:
            ticket = (*tex, *call("submit", *tex, g, color))
            call("release", *tex, want=40)
            call("close", *session, want=40)
            pixels = call("read", *ticket)[4]
            require(pixels == expected, label)
            (folder/(label+".rgba")).write_bytes(pixels)
            call("read", *ticket, want=48)
        ticket = (*tex, *call("submit", *tex, 3, 0))
        call("cancel", *ticket)
        call("cancel", *ticket, want=48)
        ticket = (*tex, *call("submit", *tex, 4, 2))
        require(call("read", *ticket)[4] == proof.GREEN, "cancel is drain")
        call("release", *tex)
        call("release", *tex, want=43)
        call("close", *session)
    finally:
        rc = client.stop()
    lines = (folder/"host.log").read_text().splitlines()
    require(rc == 0 and "device_refs 0" in lines and "decoder_empty 1" in lines and
            "released 1 com 4" in lines, "teardown")
    require(any(x.startswith("gpu "+UUID+" 4 ") and "llvmpipe" in x for x in lines), "device")
    require([x.split()[-2:] for x in lines if x.startswith("decoder ")] ==
            [["green","1"],["red","1"],["green","1"]], "clear causality")
    require(lines.count("completed 1") == 5, "event count")
    proof.write(folder/"trace.json", dict(client=os.getpid(), host=client.process.pid, calls=trace,
                exit=rc, sha256={p.name:proof.file_hash(p) for p in folder.iterdir()}))
    print("client", os.getpid(), "host", client.process.pid, "4096 pixels each blue green red, cleanup OK")
    return tex


def main(base, library, out):
    out.mkdir(mode=0o700)
    before = proof.config(base, ICD, UUID, "cpu", "")
    old = run(base, library, out/"first")
    run(base, library, out/"restarted", old)
    require(before == proof.config(base, ICD, UUID, "cpu", "") and
            proof.file_hash(library) == LOCK, "profile drift")
    proof.write(out/"profile.json", dict(profile="SOFTWARE_ONLY", host_sha256=LOCK, config=before))


if __name__ == "__main__":
    main(*(Path(x).absolute() for x in sys.argv[1:]))
