# UP003-R1 | operator handoff for one approved host test

SUBJECT.json binds the material commit, tree and bridge digest. Compare the archive
SHA256 against the separate reviewed receipt before extraction. No repository,
credentials, binaries or driver payload. Only authorized internal test transfer.
Neptune 111a6d89a466f35dad9ed5fd05623aa9edc1db6d and DXVK Native
e3386161a0fd2ae4ea3eaae0f559cf08ee705678 with six recursive submodule pins.
The original prepare.sh, source audit, proof, runner and artifact locks apply.

## Operator gates before execution

Require explicit allocation for SpanGPU GPU tests, package transfer in and
receipt transfer out. Verify INV-033 and the lab matrix with the lab owner.
Record an exclusive test lease for the assigned profile, clean/reset checks,
clock sync, hardware and driver fingerprint, independent management and recovery
route, evidence destination and shaping route. A virtual/shared allocation
needs documented physical backing, GPU API rights and isolation. No dedicated
machine requirement. No unapproved access or rental. Save the nonsecret
assignment reference and observations as an absolute local text file.
A path or a successful screen cannot validate these human gates.

Ubuntu 24.04 Linux x86_64 on an executable, private, case-sensitive filesystem,
Python 3.12, GCC/G++ 13.3.0, Git, bash, coreutils, diffutils, tar, pkg-config,
libepoxy-dev, libvulkan1, authenticated apt indexes, apt-get, dpkg-deb, CA roots,
installed trusted native ICD and working vulkaninfo with full feature output.
Use a normal service-equivalent account with access to the assigned GPU and
private /var/tmp. No sudo. The run stage downloads four hash-locked Ubuntu
packages to that build only, and fetches the two public upstream Git objects
and recursive SDK modules over HTTPS. Require approved egress and headless
Vulkan graphics access. Never replace locks, change the reported API, force
features, disable security or accept a software fallback.

## Commands in bash

Use absolute paths. Start in the directory containing hardware.tar.gz. Supply
the digest from the independent channel. The UUID comes from the actual
assigned GPU under its ICD. Match it against the lease. The screen checks
Vulkan 1.3, a combined graphics/compute queue family, required DXVK bits and extensions and push data.
Missing data blocks this conservative screen. DXVK and the actual interop
device remain authoritative. There is no hardware verdict in this package.

~~~bash
set -euo pipefail
umask 077
read -rp 'Trusted package SHA256: ' expected
[[ $expected =~ ^[0-9a-f]{64}$ ]]
printf '%s  hardware.tar.gz\n' "$expected" | sha256sum --strict -c -
pkg=$(mktemp -d /var/tmp/r1-package.XXXXXXXX)
tar -xzf hardware.tar.gz --no-same-owner -C "$pkg"
(cd "$pkg" && sha256sum --strict -c SHA256SUMS && cat SUBJECT.json)
read -rp 'Approved absolute assignment file: ' lease
read -rp 'Trusted absolute ICD JSON: ' icd
tool=$(realpath "$(command -v vulkaninfo)")
clean=(env -i PATH=/usr/bin:/bin LC_ALL=C)
"${clean[@]}" HOME=/nonexistent MESA_SHADER_CACHE_DISABLE=true VK_LOADER_LAYERS_DISABLE='~implicit~' VK_DRIVER_FILES="$icd" "$tool" --summary
read -rp 'Assigned device UUID: ' id
uuid=$(printf %s "$id" | tr -d '-' | tr A-F a-f)
function run_assigned_profile() {
    "${clean[@]}" /bin/bash "$pkg/launch.sh" "$1" "$icd" "$uuid" "$tool" "$lease"
}
run_assigned_profile screen
# Only with the approved allocation still valid and the correct device confirmed
run_assigned_profile run
~~~

Each invocation prints its fresh /var/tmp/spangpu-r1.XXXXXXXX path after
integrity validation. Record both. The run repeats admission before and after
build. On a nonzero exit or interruption retain partial receipts, capture any
remaining build logs locally, stop and investigate. Never resume in place.
On success inspect receipt/series including all nine child directories,
started/result/config, raw loader logs and library hashes, CPU rejection policy,
actual GPU UUID and queue, decoder green/red, 4096 pixels per full readback,
omitted-clear blue, wrong identity, missing backend, completion after copy,
injected busy and timeout, cleanup and repeated green/red. No injected case
counts as real device loss. No implicit CPU run. Require a separate independent
repeat on the bound configuration.

For each printed path, in a fresh shell in a private evidence directory:

~~~bash
set -euo pipefail
umask 077
read -rp 'Exact run path: ' work
[[ $work =~ ^/var/tmp/spangpu-r1\.[a-zA-Z0-9]{8}$ && $(realpath "$work") = "$work" && -O $work ]]
archive=$(mktemp ./receipt.XXXXXXXX.tar.gz)
tar -C "$work" -czf "$archive" receipt
sha256sum "$archive"
~~~

Review for sensitive paths and host data. Return only approved receipts and
hashes via the agreed secure off-machine channel. Preserve originals including
failure logs. After hash readback and authorized retention release, check for
running jobs, mounts and foreign files, retire only the recorded private
package and attempt directories through the lab cleanup procedure. Restore
the assigned profile, verify clean state and release the lease. Never change
an installed driver or close runtime descriptors to obtain a passing result.
