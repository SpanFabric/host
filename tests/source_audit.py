"""Verify the frozen upstream checkouts and compare the prior regular-file inventory."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

RENDERER = "111a6d89a466f35dad9ed5fd05623aa9edc1db6d"
SDK = "e3386161a0fd2ae4ea3eaae0f559cf08ee705678"
TREES = {"source":"0359021474f2df92508ac006b9a04dec036031a9",
         "dxvk":"c99409cc0983d66e0dc09eb929cfbfae325f7535"}
LEGACY = "2e3264cca7309cc8c435b060672bdda79cc8c1a5"
ORIGINALS = {"license-manifest.json":"26fd57d39dc8a383338632b24aa468e2edc498fb",
             "baseline.json":"e7422716e4b0c0d676c10dfa02211ae8725abdfd",
             "smoke.c":"89854c34e2fa47d89cb4fc06f7f245b2277a7f9d"}
LINKS = {"server/.clang-format":"../src/venus/.clang-format",
         "src/proxy/.clang-format":"../venus/.clang-format"}

def check(value, msg):
    if not value:
        raise ValueError(msg)

def git(root, *args):
    return subprocess.check_output(["git","--no-replace-objects","-C",str(root),*args])

def digest(data):
    return hashlib.sha256(data).hexdigest()

def inventory(path):
    records = {}
    for entry in git(path,"ls-tree","-rz","HEAD").split(b'\0')[:-1]:
        info, name = entry.split(b'\t',1)
        mode, kind, oid = info.decode().split()
        key = name.decode()
        file = path / key
        check(kind == "blob" and mode in ("100644","100755","120000"), key)
        link = mode == "120000"
        check(file.is_symlink() == link, key)
        data = os.readlink(file).encode() if link else file.read_bytes()
        check(hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()==oid,key)
        rec = dict(mode=mode,oid=oid,sha256=digest(data))
        if link:
            rec.update(target=data.decode())
        records[key] = rec
    return records

def compare(records, previous):
    links = {k:v.get("target") for k,v in records.items() if v["mode"]=="120000"}
    check(links == LINKS,"UP003-FB-002 symlink set or target differs")
    files = {k:v["sha256"] for k,v in records.items() if k not in links}
    check(len(previous)==572 and files=={r["path"]:r["sha256"] for r in previous},
          "regular-file coverage differs")

def audit(base, historical):
    old = json.loads((historical/"license-manifest.json").read_bytes())
    baseline = json.loads((historical/"baseline.json").read_bytes())
    for name in ORIGINALS:
        data=(historical/name).read_bytes()
        oid=hashlib.sha1(b"blob %d\0"%len(data)+data).hexdigest()
        check(oid==ORIGINALS[name], "foreign historical metadata")
    check(old["upstream_commit"]==RENDERER and baseline["sdk"]["commit"]==SDK,"baseline")
    snapshots = {}
    for name,pin in [("source",RENDERER),("dxvk",SDK)]+[
            ("dxvk/"+x["path"],x["commit"]) for x in baseline["sdk"]["submodules"]]:
        repo = base/name
        commit,tree = git(repo,"rev-parse","HEAD","HEAD^{tree}").decode().split()
        check(commit==pin and tree==TREES.get(name,tree),name)
        check(not git(repo,"status","--porcelain","--untracked-files=all"),"dirty "+name)
        git(repo,"fsck","--no-dangling")
        notices = {p.relative_to(repo).as_posix():digest(p.read_bytes())
                   for p in repo.glob("*") if p.is_file() and
                   p.name.lower().startswith(("copying","license","notice"))}
        snapshots[name] = dict(commit=commit,tree=tree,root_notices=notices)
    check(len(snapshots)==8 and (base/"dxvk/include/native/dxvk_shared_resource.h").is_file(),"SDK")
    for item in baseline["upstream"]["license_files"]:
        path = "source/COPYING" if "virgl" in item["path"] else "dxvk/LICENSE"
        check(digest((base/path).read_bytes())==item["sha256"],path)
    entries = inventory(base/"source")
    compare(entries, old["files"])
    return dict(checkouts=snapshots,legacy=LEGACY,legacy_omissions=sorted(LINKS),
                source_inventory=entries,license_review="PARTIAL_NO_DISTRIBUTION")

if __name__ == "__main__":
    print(json.dumps(audit(Path(sys.argv[1]), Path(sys.argv[2])), indent=2))
