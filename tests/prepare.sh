#!/bin/bash
# Ubuntu 24.04 x86_64, empty private directory, historical inputs exported by Windows Git.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
test "$#" = 1
export PATH="$PWD/tools/usr/bin:/usr/bin:/bin" PYTHONPATH="$PWD/tools/usr/lib/python3/dist-packages"
test ! -e source && test ! -e dxvk || exit 1
apt-get download meson=1.3.2-1ubuntu1 ninja-build=1.11.1-2 glslang-tools=15.1.0-2~ubuntu0.24.04.2 vulkan-tools=1.3.275.0+dfsg1-1
sha256sum -c "$here/tools.sha256"
while read -r hash file; do dpkg-deb -x "$file" tools; done < "$here/tools.sha256"
git init -q source; git -C source fetch --depth=1 https://github.com/utmapp/virglrenderer 111a6d89a466f35dad9ed5fd05623aa9edc1db6d; git -C source checkout -q --detach FETCH_HEAD
git init -q dxvk; git -C dxvk fetch --depth=1 https://github.com/osy/dxvk e3386161a0fd2ae4ea3eaae0f559cf08ee705678; git -C dxvk checkout -q --detach FETCH_HEAD
git -C dxvk submodule update --init --recursive --depth=1 --jobs 4 > sub.log 2>&1 || { tail sub.log; exit 1; }
git -C dxvk submodule status --recursive; git -C source rev-parse HEAD HEAD^{tree}; git -C source ls-files -s | grep ^120
python3 -B "$here/source_audit.py" . "$1" > inventory.json
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1785038760 CC=/usr/bin/gcc CXX=/usr/bin/g++ LDFLAGS=-Wl,--build-id=sha1
meson setup --wrap-mode=nodownload --buildtype=release -Dnative_headless=true -Dnative_sdl3=disabled -Dnative_sdl2=disabled -Dnative_glfw=disabled -Denable_d3d8=false -Denable_d3d9=false -Denable_d3d10=false sdk-build dxvk > sconf.log 2>&1 || { tail sconf.log; exit 1; }
export LC_ALL=C TZ=UTC SOURCE_DATE_EPOCH=1785038760 CC=/usr/bin/gcc CXX=/usr/bin/g++ LDFLAGS=-Wl,--build-id=sha1
export PKG_CONFIG_PATH=$PWD/sdk-build/meson-uninstalled
export CFLAGS="-O2 -ffile-prefix-map=$PWD=/build -fdebug-prefix-map=$PWD=/build" CXXFLAGS="-ffile-prefix-map=$PWD=/build -fdebug-prefix-map=$PWD=/build"
meson setup --wrap-mode=nodownload --buildtype=release --prefix=/usr -Db_ndebug=false -Dneptune=true -Dvenus=false -Dplatforms=[] -Dvtest=false -Dtests=false -Dvideo=false -Ddrm-renderers=[] -Dtracing=none rbuild source > conf.log 2>&1 || { tail conf.log; exit 1; }
ninja -C rbuild -j3 > rb.log 2>&1
ninja -C sdk-build -j5 > dx.log 2>&1
gcc -Wall -Wextra -Werror -Isource/src -Irbuild/src "$1/smoke.c" -ldl -o smoke
./smoke "$PWD/rbuild/src/libvirglrenderer.so.1.11.0"
python3 -B "$here/link_proof.py" .
