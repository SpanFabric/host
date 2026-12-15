"""Build the IPC bridge in a fresh directory, without modifying the core build."""
from pathlib import Path
import subprocess
import sys

here = Path(__file__).resolve().parent
sys.path.insert(0, str(here.parent/"tests"))
import run_neptune_gpu_proof as proof
from core_link import compile_object, link

base = Path(sys.argv[1]).resolve(strict=True)
out = Path(sys.argv[2]).absolute()
out.mkdir(mode=0o700)
proof.subjects(base)
sources = [here.parent/"src"/"execution.cpp", here.parent/"src"/"neptune.c"]
objects = []
for build, needle, compiler, source, expected in zip(
        ["sdk-build", "rbuild"], ["d3d11_main.cpp", "npt_context.c"], ["g++","gcc"], sources,
        ["839650d20b179e5881c5952f7b5e64fc9eaba8feef5eea7a16cda4b2c43dc7f0",
         "15f5ab9583f3a617b9ffa14af8a12c2462344bfcc0fcb1d4c232cbc56b24983b"], strict=True):
    obj = out/(source.stem+".o")
    compile_object(base, build, needle, compiler, source, obj)
    if proof.file_hash(obj) != expected:
        raise ValueError("unreviewed core object")
    objects.append(obj)
bridge = out/"native.o"
subprocess.run(["g++","-std=c++17","-Wall","-Wextra","-Werror","-O2","-fPIC",
                "-c",here/"native.cpp","-o",bridge], check=True)
library = out/"host.so"
link(base, library, ["-shared","-Wl,-z,defs",bridge,*objects])
if proof.file_hash(library) != "6d83b4fcc17f62c67dd36a038046572c0df6fd3216de6e80c4780d5048a1f6bb":
    raise ValueError("unreviewed IPC build")
print(proof.file_hash(library), library)
