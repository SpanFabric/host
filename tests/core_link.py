import json
import shlex
import subprocess


def compile_object(base, build, needle, compiler, src, obj):
    entries = json.loads((base/build/'compile_commands.json').read_text())
    cmd, = [e['command'] for e in entries if e['file'].endswith('/'+needle)]
    flags = [x for x in shlex.split(cmd) if x.startswith(('-I','-D','-std='))]
    subprocess.run([compiler,*flags,'-O2','-Wall','-Wno-unused-parameter','-Wno-missing-field-initializers',
                    '-c',src,'-o',obj],check=True,cwd=base/build)


def link(base, target, objects):
    subprocess.run(['g++','-o',target,*objects,'-Wl,--start-group',
                'rbuild/src/libvirgl.a','rbuild/src/mesa/libmesa.a','rbuild/src/gallium/libgallium.a',
                *sorted((base/'rbuild/src/libvirglrenderer.so.1.11.0.p').glob('*.o')),
                '-Wl,--end-group','-lepoxy','-Wl,--no-as-needed','-l:libvulkan.so.1','-ldl','-pthread'],check=True,cwd=base)
