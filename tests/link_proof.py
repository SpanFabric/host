#!/usr/bin/env python3
"""Link both consumers and lifecycle tests to the same host and pinned renderer objects."""
from pathlib import Path
import sys
import subprocess
from core_link import compile_object, link

here = Path(__file__).resolve().parent
base = Path(sys.argv[1]).resolve()
compile_object(base, 'rbuild','npt_context.c','gcc',here/'../src/neptune.c',base/'decoder.o')
compile_object(base, 'sdk-build','d3d11_main.cpp','g++',here/'../src/execution.cpp',base/'execution.o')
for name, src in [('proof','proof.cpp'), ('local','../local.cpp'), ('lifecycle','lifecycle.cpp')]:
    subprocess.run(['g++','-std=c++17','-O2','-Wall','-Wextra','-Werror','-c',here/src,
                    '-o',name+'.o'],check=True,cwd=base)
    link(base, name, [name+'.o', 'execution.o', 'decoder.o'])
