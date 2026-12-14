import json
from pathlib import Path
import subprocess
import sys
import hashlib

DEST = Path(sys.argv[1])
DEST.mkdir()
# The preserved history is in the docs Git store. The host checkout
# already carries the three hash-pinned fixtures for normal builds.
root = Path(sys.argv[2]).resolve(strict=True)
def blob(ref):
    return subprocess.check_output(["git","--no-replace-objects","-C",str(root),"cat-file","blob",ref])

prefix="2e3264cca7309cc8c435b060672bdda79cc8c1a5:governance/05-upstreams/baselines/UP-003/20261022/"
for file in ("license-manifest.json","baseline.json","raw/smoke.c"):
    (DEST/Path(file).name).write_bytes(blob(prefix+file))
before="0ee004ae6d4b7caa96a666275c65f5412a8b6eee"
after="ad0eb9c334ea01c811db438d72a032154782df3a"
def transition(parent, child):
    policy=json.loads(blob(parent+":.steward/verification-policy.yaml"))
    start=json.loads(blob(parent+":verification/state.yaml"))["status"]
    state=json.loads(blob(child+":verification/state.yaml"))
    edge=state["transition"]
    return dict(parent=parent,child=child,edge=edge,
                allowed=start==edge["from"] and state["status"]==edge["to"] and
                any(t["from"]==start and t["to"]==edge["to"] and
                    edge["authority"] in t["authorities"] for t in policy["transitions"]))
old=transition(before,after)
print(json.dumps(old))
if old["allowed"] or old["edge"]["from"]!="ACCEPTED":
    raise ValueError("UP003-FB-001 historical regression was not reproduced")
