#!/usr/bin/env python3
"""Local observation only. Exit 0 means the selected series matched its oracles.
No path in this test grants a hardware verdict, lease, or independent authority.
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import secrets
import subprocess
import time
from source_audit import audit, check, digest

HERE = Path(__file__).resolve().parent
BLUE = bytes((0,0,255,255))*4096
GREEN = bytes((0,255,0,255))*4096
RED = bytes((255,0,0,255))*4096
ARTIFACTS = ("proof","rbuild/src/libvirgl.a","rbuild/src/libvirglrenderer.so.1.11.0",
             "sdk-build/src/d3d11/libdxvk_d3d11.so.0.20701",
             "sdk-build/src/dxgi/libdxvk_dxgi.so.0.20701","local","lifecycle")
SERIES = ("missing","green","red","wrong","omit","map-busy","timeout","green","red")

def file_hash(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()

def write(p, data):
    with p.open("x", encoding="utf-8") as f:
        json.dump(data,f,indent=2,sort_keys=True)
        f.write("\n")

def subjects(base):
    lock = json.loads((HERE/"ubuntu24-artifacts.json").read_bytes())
    check(all((base/path).resolve(strict=True)==base/path for path in ARTIFACTS),"artifact alias")
    hashes = {path:file_hash(base/path) for path in ARTIFACTS}
    check(hashes==lock, "unreviewed build or drift")
    return hashes

def tight(data, pitch):
    check(256 <= pitch <= 1048576 and len(data) >= 63*pitch+256,"pitch")
    return b"".join(data[y*pitch:y*pitch+256] for y in range(64))

def validate(case, stdout, result, raw, uuid, epoch, diagnostic):
    lines = stdout.splitlines()
    markers = [s for s in lines if s.startswith(("submitted ","completed ","decoder ","pixels "))]
    if "create_hr 80004005" in lines and not markers:
        raise ValueError("DEVICE_CREATION_FAILED"+("_FD_DELTA" if result==61 else ""))
    check("device_refs 0" in lines and re.search(
        r"^teardown (\d+) \1 1 result "+str(result)+r"$",stdout,re.M),"cleanup")
    if case == "missing":
        check(result==11 and not markers and not raw,"missing library")
        return "MISSING_BACKEND"
    if result==12:
        raise ValueError("DEVICE_CREATION_FAILED")
    if case=="wrong":
        check(result==14 and not markers and not raw,"wrong identity")
    if case=="software":
        check(result==15 and not markers and not raw,"software admission")
    info, = [s.split() for s in lines if s.startswith("gpu ")]
    check(len(info)>=11 and info[1]==uuid and "create_hr 00000000" in lines,"actual device")
    cpu = info[2]=="4" or info[7]=="13"
    if case=="software":
        check(cpu,"software control must exercise CPU")
        return "SOFTWARE_REJECTED"
    check(cpu if diagnostic else not cpu and info[2] in ("1","2","3"),"profile")
    if case=="wrong":
        return "WRONG_DEVICE"
    if case=="map-busy":
        check("fault map_busy_once" in lines and "map_hr 887a000a" in lines,"busy injection")
    color = "red" if case=="red" else "green"
    expected = [] if case=="omit" else [
        f"decoder {epoch} {(epoch<<32)+1} {(epoch<<32)+2} ff004c2b {color} 1"]
    expected.append(f"submitted {epoch}")
    if case=="timeout":
        check(result==27 and markers==expected and not raw and
              "fault withheld_completion" in lines,"injected timeout")
        return "INJECTED_TIMEOUT"
    expected.append(f"completed {epoch}")
    check(markers[:-1]==expected and len(markers)==len(expected)+1,"order/identity")
    match=re.fullmatch(r"pixels 4096 pitch (\d+) mismatches (\d+)",markers[-1])
    check(match and 256<=int(match[1])<=1048576,"readback metadata")
    if case=="omit":
        check(result==32 and raw==BLUE and raw!=GREEN and int(match[2])==4096,"causal control")
        return "OMITTED_CLEAR_RETAINED_SENTINEL"
    check(result==0 and int(match[2])==0 and len(raw)==16384 and tight(raw,256)==(RED if case=="red" else GREEN),"pixel oracle")
    return "DIAGNOSTIC_CPU_READBACK" if diagnostic else "DEVICE_READBACK_REVIEW_REQUIRED"

def config(base, icd, uuid, profile, lib):
    check(re.fullmatch("[a-f0-9]{32}",uuid) and int(uuid,16),"UUID")
    check(profile in ("hardware","cpu"),"profile")
    return dict(uuid=uuid,profile=profile,icd=str(icd),icd_sha256=file_hash(icd),
                library_path=lib,artifacts=subjects(base),
                sources={p.relative_to(HERE.parent).as_posix():file_hash(p)
                         for p in [*sorted(HERE.iterdir()), *sorted((HERE.parent/"src").iterdir()),
                                   HERE.parent/"local.cpp"]
                         if p.suffix in (".c",".cpp",".hpp",".py",".sh",".sha256",".json")})

def environment(base, dest, cfg, case):
    uuid=cfg["uuid"]
    env=dict(LD_DEBUG="files",PATH="/usr/bin:/bin",LC_ALL="C",HOME=str(dest),XDG_CACHE_HOME=str(dest),
             DXVK_FILTER_DEVICE_UUID=uuid,DXVK_WSI_DRIVER="Headless",
             DXVK_LOG_PATH="none",MESA_SHADER_CACHE_DISABLE="true",DXVK_SHADER_CACHE="0",DXVK_STATE_CACHE="0",
             VK_DRIVER_FILES=cfg["icd"],VK_LOADER_LAYERS_DISABLE="~implicit~",
             NPT_D3D11_LIBRARY_PATH=str(dest/"absent" if case=="missing" else base/ARTIFACTS[3]),
             NPT_DXGI_LIBRARY_PATH=str(base/ARTIFACTS[4]),NPT_D3D12_LIBRARY_PATH=str(dest/"absent"))
    if cfg["library_path"]:
        env["LD_LIBRARY_PATH"]=cfg["library_path"]
    return env


def execute(base, dest, cfg, case, epoch):
    dest.mkdir()
    uuid=cfg["uuid"]
    diagnostic=cfg["profile"]=="cpu" and case!="software"
    # The real DXVK device filter stays fixed. Mismatch the requested identity
    # after querying the actual D3D device, before any renderer submission.
    requested=uuid if case!="wrong" else ("%032x"%(int(uuid,16)^1))
    env=environment(base,dest,cfg,case)
    args=[str(base/"proof"),case,str(epoch),requested,"diagnostic" if diagnostic else "strict"]
    check(json.loads((dest.parent/"config.json").read_bytes())==cfg,"stale config")
    record=dict(args=args,env=env,epoch=epoch,case=case,attempt=dest.name,
                config_sha256=file_hash(dest.parent/"config.json"),hardware_verdict="NOT_ESTABLISHED")
    write(dest/"started.json",record)
    start=time.monotonic()
    try:
        with (dest/"out.log").open("xb") as out,(dest/"err.log").open("xb") as err:
            with subprocess.Popen(args,cwd=dest,env=env,stdout=out,stderr=err) as p:
                record["child_pid"]=p.pid
                try:
                    record["exit"]=p.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    p.kill()
                    p.wait()
                    raise ValueError("PROCESS_DEADLINE")
        record["seconds"]=time.monotonic()-start
        record["reaped"]=True
        stdout=(dest/"out.log").read_text()
        record["logs"]={name:file_hash(dest/name) for name in ("out.log","err.log")}
        modules={str(Path(line[7:]).resolve(strict=True)) for line in stdout.splitlines()
                 if line.startswith("module ")}
        check(file_hash(base/"proof")==cfg["artifacts"]["proof"],"proof drift")
        record["loaded"]={name:file_hash(Path(name)) for name in sorted(modules)}
        # Include transient modules unloaded before the end-of-case snapshot.
        loader=(dest/"err.log").read_text(errors="replace")
        transient={Path(p.strip()).resolve(strict=True) for p in
                   re.findall(r"calling init: (/.+)",loader)}
        record["initialized"]={str(p):file_hash(p) for p in sorted(transient)}
        check(transient,"loader trace unavailable")
        for path in ARTIFACTS[3:5]:
            if case=="missing" and path==ARTIFACTS[3]:
                check(str(base/path) not in modules,"missing backend silently loaded")
            else:
                check(record["loaded"].get(str(base/path))==cfg["artifacts"][path],"loaded DXVK")
        check(subjects(base)==cfg["artifacts"] and file_hash(Path(cfg["icd"]))==cfg["icd_sha256"],"drift")
        raw=dest/"pixels.rgba"
        pixels=raw.read_bytes() if raw.exists() else b""
        record["pixel_sha256"]=digest(pixels) if pixels else None
        record["expected_sha256"]=digest(RED if case=="red" else GREEN)
        record["observation"]=validate(case,stdout,record["exit"],pixels,uuid,epoch,diagnostic)
        if case=="timeout":
            check(record["seconds"]>=10,"early timeout")
        return True
    except (ValueError,OSError) as exc:
        record["error"]=str(exc)
        return False
    finally:
        write(dest/"result.json",record)
        print(dest.name,record.get("observation"),record.get("exit"),record.get("error"),flush=True)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--base",required=True,type=Path)
    parser.add_argument("--attempt",required=True,type=Path)
    parser.add_argument("--profile",choices=["cpu","hardware"],required=True)
    parser.add_argument("--uuid",required=True)
    parser.add_argument("--icd",type=Path,required=True)
    parser.add_argument("--library-path",default="")
    parser.add_argument("--legacy",required=True,type=Path)
    args=parser.parse_args()
    base=args.base.resolve(strict=True)
    dest=args.attempt.absolute()
    dest.mkdir()  # exclusive, also rejects existing links
    check(all(Path(p).is_absolute() for p in args.library_path.split(":"))
          or not args.library_path,"relative library path")
    sources=audit(base,args.legacy)
    check(sources==json.loads((base/"inventory.json").read_bytes()),"source drift")
    cfg=config(base,args.icd.resolve(strict=True),args.uuid,args.profile,args.library_path)
    cfg.update(inventory_sha256=file_hash(base/"inventory.json"))
    write(dest/"config.json",cfg)
    ids=set()
    for case in (("software",) if args.profile=="cpu" else ())+SERIES:
        epoch=secrets.randbelow(0xffffffff)+1
        check(epoch not in ids,"epoch collision")
        ids.add(epoch)
        if not execute(base,dest/f"{len(ids):02}-{case}-{epoch}",cfg,case,epoch):
            return 1
    check(config(base,args.icd.resolve(strict=True),args.uuid,args.profile,args.library_path)
          =={k:v for k,v in cfg.items() if k!="inventory_sha256"},"configuration drift")
    identities=set()
    for path in dest.glob("*/out.log"):
        identities.update(line for line in path.read_text().splitlines() if line.startswith(("gpu ","driver ")))
    check(len(identities)==2,"inconsistent GPU or driver across attempts")
    write(dest/"observations.json",dict(cases=len(ids),hardware_verdict="NOT_ESTABLISHED",
                                        profile=args.profile,requires_independent_review=True))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
