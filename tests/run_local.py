#!/usr/bin/env python3
"""Exercise the local CPU client, shared lifecycle and original Neptune oracles."""
import argparse
import json
import re
from pathlib import Path
import subprocess
import sys
import run_neptune_gpu_proof as proof


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--legacy", type=Path, required=True)
    parser.add_argument("--attempt", type=Path, required=True)
    parser.add_argument("--icd", type=Path, required=True)
    parser.add_argument("--uuid", required=True)
    a = parser.parse_args()
    base = a.base.resolve(strict=True)
    icd = a.icd.resolve(strict=True)
    dest = a.attempt.absolute()
    dest.mkdir(mode=0o700)
    subprocess.run([sys.executable, "-B", proof.HERE/"run_neptune_gpu_proof.py",
                    "--base", base, "--legacy", a.legacy, "--attempt", dest/"proof",
                    "--profile", "cpu", "--icd", icd, "--uuid", a.uuid], check=True)
    cfg = json.loads((dest/"proof/config.json").read_bytes())
    inventory = cfg.pop("inventory_sha256")
    results = []
    for case in ("green", "red", "lifecycle"):
        folder = dest/case
        folder.mkdir()
        args = [base/"lifecycle", a.uuid] if case=="lifecycle" else [
            base/"local", a.uuid, case, "pixels.rgba"]
        env = proof.environment(base,folder,cfg,case)
        proof.check(proof.config(base,icd,a.uuid,"cpu","")==cfg,"config drift")
        proof.write(folder/"started.json",dict(args=list(map(str,args)), env=env))
        with (folder/"out.log").open("xb") as out, (folder/"err.log").open("xb") as err:
            subprocess.run(args,cwd=folder,env=env,stdout=out,stderr=err,check=True,timeout=60)
        lines = (folder/"out.log").read_text().splitlines()
        count = 10 if case=="lifecycle" else 1
        proof.check(lines.count("device_refs 0")==lines.count("decoder_empty 1")==count,"teardown")
        devices = [line for line in lines if line.startswith("gpu ")]
        proof.check(len(devices)==count and all(line.startswith("gpu "+a.uuid+" 4 ")
                    and "llvmpipe" in line for line in devices), "software profile")
        if case=="lifecycle":
            proof.check(lines[-1]=="software lifecycle verified" and
                        len([s for s in lines if s.startswith("cycle ")])==6 and
                        "released 0 com 2" in lines and "fault withheld_completion" in lines
                        and "deadline expired, worker retired" in lines, "series")
        else:
            proof.check((folder/"pixels.rgba").read_bytes()==(
                proof.RED if case=="red" else proof.GREEN), "client readback")
        proof.check(proof.config(base,icd,a.uuid,"cpu","")==cfg,"post-run drift")
        loader = (folder/"err.log").read_text(errors="replace")
        modules = {Path(p.strip()).resolve(strict=True) for p in re.findall(r"calling init: (/.+)", loader)}
        hashes = {str(p):proof.file_hash(p) for p in sorted(modules)}
        for path in proof.ARTIFACTS[3:5]:
            proof.check(hashes.get(str(base/path))==cfg["artifacts"][path], "loaded DXVK")
        results.append(dict(case=case, devices=devices, initialized=hashes, files={
            p.name:proof.file_hash(p) for p in sorted(folder.iterdir()) if p.is_file()}))
        print("local software",case,"verified",flush=True)
    proof.check(proof.file_hash(base/"inventory.json")==inventory,"inventory drift")
    proof.write(dest/"local.json",dict(results=results,hardware="NOT_ESTABLISHED",
                                      config_sha256=proof.file_hash(dest/"proof/config.json")))


if __name__=="__main__":
    main()
