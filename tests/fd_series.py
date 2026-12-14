"""WSL/Dozen attribution experiment. Completion records data, never waives FD drift."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def summarize(log, rounds):
    steps = {}
    devices = []
    modules = set()
    for line in log.splitlines():
        key, *v = line.split("\t")
        if key == "pid":
            pid = int(v[0])
        elif key == "step":
            index = (int(v[0]), v[1])
            if index in steps:
                raise ValueError("duplicate snapshot")
            current = steps[index] = {}
        elif key == "observer":
            observer = int(v[0])
        elif key == "fd":
            fd = int(v[0])
            if fd == observer or fd in current or len(v) != 7:
                raise ValueError("corrupt FD observation")
            current[fd] = v[1:]
        elif key == "lib":
            modules.add(v[0])
        elif key == "device":
            devices.append(v)
        else:
            raise ValueError(key)
    baseline = steps[0, "initial"]
    if set(baseline) != {0, 1, 2}:
        raise ValueError("inherited descriptors")
    ends = [steps[i, "end"] for i in range(1, rounds+1)]
    final = steps[rounds, "settled"]
    changed = [f"{i}/{name}" for (i, name), row in steps.items() if row != baseline]
    return dict(pid=pid, devices=devices, libraries=sorted(modules),
                first_delta=changed[0] if changed else None,
                end_counts=list(map(len, ends)), settled=len(final),
                end_sets_equal=all(row == ends[0] for row in ends+[final]),
                returned_to_baseline=all(row == baseline for row in ends+[final]))


def main(work, dest):
    dest.mkdir(mode=0o700)
    program = work/"lifetime"
    runs = {}
    for label, mode, rounds, trace in [
        ("idle", "idle", 8, False),
        ("dxcore", "/usr/lib/wsl/lib/libdxcore.so", 8, True),
        ("d3d", "/usr/lib/wsl/lib/libd3d12.so", 8, True),
        ("reload", "reload", 8, True),
        ("stack", "vulkan", 1, True),
        *[(prefix+suffix, "vulkan", count, traced) for prefix in ("cpu", "dzn")
          for suffix, count, traced in (("-series", 8, True), ("-plain", 8, False),
                                          ("-a", 1, False), ("-b", 1, False), ("-c", 1, False))],
    ]:
        icd = work/"dzn/dzn.json"
        env = dict(PATH="/usr/bin:/bin", LC_ALL="C", HOME=str(dest),
                   MESA_SHADER_CACHE_DISABLE="true", VK_LOADER_LAYERS_DISABLE="~implicit~")
        if label.startswith("cpu"):
            icd = Path("/usr/share/vulkan/icd.d/lvp_icd.json")
        else:
            env["LD_LIBRARY_PATH"] = str(work/"dzn/local/usr/lib/x86_64-linux-gnu")+":/usr/lib/wsl/lib"
        env["VK_DRIVER_FILES"] = str(icd)
        args = [str(program), mode, str(rounds)]
        if trace:
            calls = ["-k", "-e", "trace=open,openat"] if label == "stack" else [
                "-e", "trace=open,openat,openat2,close,close_range,dup,dup2,dup3,fcntl"]
            args = [str(work/"tools/usr/bin/strace"), "-f", "-yy", *calls,
                    "-P", "/dev/dxg", "-o", str(dest/(label+".trace")), *args]
        with (dest/(label+".out")).open("xb") as out, (dest/(label+".err")).open("xb") as err:
            subprocess.run(args, env=env, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                           check=True, timeout=60, cwd=dest)
        sample = summarize((dest/(label+".out")).read_text(), rounds)
        if mode in ("reload", "vulkan"):
            devices = sample["devices"]
            expected = ["4"] if label.startswith("cpu") else ["2", "4318", "7040"]
            if len(devices) != rounds or any(d != devices[0] or d[:len(expected)] != expected for d in devices):
                raise ValueError("unexpected physical device")
        files = [program, icd, *map(Path, sample["libraries"])]
        sample.update(command=args, env=env, hashes={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files})
        runs[label] = sample
        print(label, sample["first_delta"], sample["end_counts"], sample["settled"], flush=True)
    (dest/"series.json").write_text(json.dumps(runs, indent=2)+"\n")


if __name__ == "__main__":
    main(Path.cwd(), Path(sys.argv[1]).absolute())
