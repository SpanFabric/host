#!/bin/bash
# Run only from a freshly unpacked, authenticated package on an assigned test host.
set -euo pipefail
umask 077
ulimit -c 0
test "$#" = 5 || { echo 'screen|run ABS_ICD UUID ABS_VULKANINFO ABS_ASSIGNMENT' >&2; exit 2; }
case "$1" in screen|run) ;; *) exit 2;; esac
for f in "$2" "$4" "$5"; do [[ $f = /* && -s $f && -f $f ]] || exit 2; done
[[ $3 =~ ^[0-9a-f]{32}$ ]] || exit 2
test "$(id -u)" != 0
test -x "$4"
pkg=$(cd "$(dirname "$0")" && pwd -P)
cd "$pkg"
verify() {
    sha256sum --strict -c SHA256SUMS
    test -z "$(find . ! -type d ! -type f -print -quit)"
    find . -type f ! -path ./SHA256SUMS -printf '%P\n' | sort | diff - <(cut -c67- SHA256SUMS | sort)
}
verify
work=$(mktemp -d /var/tmp/spangpu-r1.XXXXXXXX)
echo "$work"
mkdir "$work/home" "$work/build" "$work/receipt"
export HOME="$work/home" GIT_CONFIG_NOSYSTEM=1 GIT_TERMINAL_PROMPT=0
receipt=$work/receipt
cp "$5" "$receipt/assignment.txt"
cp SUBJECT.json SHA256SUMS "$receipt/"
cd "$work/build"
function finish() {
    local rc=$?
    echo "$rc" > "$receipt/exit-code"
    for log in ./*.log inventory.json; do
        if [[ -f $log ]]; then cp "$log" "$receipt/"; fi
    done
    exit "$rc"
}
trap finish EXIT
{
    uname -smr
    cat /etc/os-release
    python3 --version
    gcc --version
    g++ --version
    git --version
    pkg-config --modversion epoxy
    dpkg-query -W libvulkan1 libc6 libstdc++6 libepoxy-dev
    sha256sum "$2" "$4"
} > "$receipt/environment"
test "$(uname -sm)" = "Linux x86_64"
grep -qx 'ID=ubuntu' /etc/os-release
grep -qx 'VERSION_ID="24.04"' /etc/os-release
test "$(gcc -dumpfullversion)" = 13.3.0
test "$(g++ -dumpfullversion)" = 13.3.0
python3 -B -c 'import sys,ctypes; ctypes.CDLL("libvulkan.so.1"); sys.exit(sys.version_info[:2] != (3,12))'
probe() {
    python3 -B "$pkg/admit.py" --tool "$4" --icd "$2" --uuid "$3" --output "$receipt/$1"
}
probe before "$2" "$3" "$4"
if [[ $1 = screen ]]; then exit 0; fi
# Build only on explicit run. Never weaken the artifact lock or reuse a partial attempt.
bash "$pkg/prepare.sh" "$pkg/legacy" > "$receipt/build.log" 2>&1
(cd "$pkg" && verify)
probe after "$2" "$3" "$4"
python3 -B - "$receipt" <<'PY'
import json, sys
from pathlib import Path
def sample(name):
    record = json.loads((Path(sys.argv[1])/name/"screen.json").read_bytes())
    for key in ("HOME", "XDG_CACHE_HOME"):
        del record["env"][key]
    return record
if sample("before") != sample("after"):
    sys.exit("device or tool drift")
PY
python3 -B "$pkg/run_neptune_gpu_proof.py" --base . --legacy "$pkg/legacy" \
    --attempt "$receipt/series" --profile hardware --uuid "$3" --icd "$2" \
    2>&1 | tee "$receipt/runner.log"
