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
        ["08fb7be174c07ef17dc333a86f0fe057043a1349ac0cc0777b3ef47b4d0655ae",
         "ffb0b415c546fe2cd8e00f5e26f9013259cd3f9fcfc95789b32ac94ea4908d37"], strict=True):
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
if proof.file_hash(library) != "0642b46dd5fc8956024c63511c3aeef32839592e8bcc85999941802f383acc84":
    raise ValueError("unreviewed IPC build")
print(proof.file_hash(library), library)
