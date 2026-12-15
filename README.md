# SpanGPU host | local Neptune core

This is a scoped Linux x86_64 software execution path. It grants no phase or
hardware verdict. The API in src/execution.hpp links into both local.cpp and
tests/proof.cpp. Both use the same execution.o and decoder.o. There is no
change to the frozen UP003-R1 package retained in the docs staging history. Never mix
its launch script, historical locks or manifest with a new checkout.

## Replay on the bound Ubuntu 24.04 llvmpipe profile

From this checkout in WSL, with the prerequisites in tests/README.md and the
trusted installed Mesa llvmpipe ICD. The first command builds the two upstream
pins and all callers in a new private native directory. The second runs the
original ten CPU cases and checks the independent client files and lifecycle.

~~~bash
set -euo pipefail
ulimit -c 0
repo=$PWD
legacy="$repo/verification/reports/up003-r1/20261212/legacy"
build=$(mktemp -d /var/tmp/spangpu-core.XXXXXXXX)
cd "$build"
bash "$repo/tests/prepare.sh" "$legacy"
python3 -B "$repo/tests/run_local.py" --base . --legacy "$legacy" --attempt run-01 --uuid 6d65736132352e322e382d3075627500 --icd /usr/share/vulkan/icd.d/lvp_icd.json
~~~

Each run requires a fresh attempt path. Use the actual 32 lowercase hex UUID
for the selected ICD. Inspect run-01/local.json, proof/config.json, per-case
logs and pixels.rgba. To invoke only the small consumer from that build:

~~~bash
uuid=6d65736132352e322e382d3075627500
cpu=(env -i HOME="$PWD" PATH=/usr/bin:/bin LC_ALL=C MESA_SHADER_CACHE_DISABLE=true VK_LOADER_LAYERS_DISABLE='~implicit~' VK_DRIVER_FILES=/usr/share/vulkan/icd.d/lvp_icd.json DXVK_FILTER_DEVICE_UUID="$uuid" DXVK_WSI_DRIVER=Headless DXVK_LOG_PATH=none DXVK_SHADER_CACHE=0 DXVK_STATE_CACHE=0 NPT_D3D11_LIBRARY_PATH="$PWD/sdk-build/src/d3d11/libdxvk_d3d11.so.0.20701" NPT_DXGI_LIBRARY_PATH="$PWD/sdk-build/src/dxgi/libdxvk_dxgi.so.0.20701" NPT_D3D12_LIBRARY_PATH="$PWD/absent")
timeout 30 "${cpu[@]}" ./local "$uuid" green green.rgba
~~~

## API and ownership

* Same-process trusted calls only, no fork during a session. The process owns the
  global Neptune renderer exclusively. A mutex serializes all transitions and
  backend calls, including bounded polling. No cross-process identity or auth service.
  The host issues a fresh random 64-bit incarnation per open plus a nonwrapping
  process-local epoch. The first isolated harness process can seed its wire epoch
  through probe.hpp. Handles are typed values, never serialized pointers or FDs.
  Do not share mutable output arguments across threads. Invalid or stale input
  leaves outputs untouched. Status codes are in execution.hpp.
* Only exact 64 x 64 RGBA8 frames, full range, no caller strides or offsets.
  Two active textures maximum. Each uses 16 KiB logical pixels and 16 KiB
  staging, plus a view and event. Driver-internal memory is outside this bound.
  The next successful creation ID starts at one, increases strictly and never
  wraps or reuses a released ID. Failed allocations roll back all acquired refs.
  A duplicate request is rejected. Unknown, released and stale session references
  are distinct. Slot storage may be reused. No durable state or recovery of old IDs.
* At most one ticket outstanding. submit requires the current per-texture
  generation, initially zero. Every accepted operation advances it, including a
  read-only copy. Each accepted Clear becomes one fixed Neptune packet. The context
  borrows the immediate context and view under two dispatch-local wire IDs and
  unregisters them synchronously. Creation, blue initialization, CopyResource,
  event End/Flush/GetData, health checks, Map/Unmap and COM Release are direct D3D11.
  No Neptune CPU fence is treated as execution completion. No Neptune blob,
  SHM, exported handle or persistent FD is acquired. Map is borrowed until Unmap.
* read publishes packed pixels only after completion, pitch validation, Unmap
  and health check. cancel drains and discards the copy without undoing a Clear.
  Before consumption, new work, release and close return Busy. Complete or cancel
  the ticket first. Generation checks prevent stale completion and duplicate use.
  A poisoned session can only be closed. An ambiguous timeout or backend failure
  in finish retires the worker, even after close. The synthetic withheld completion
  has positively observed the event, permitting a fresh epoch after teardown.
* The ten-second deadline runs from copy submission, including caller delay.
  It cannot interrupt foreign blocking calls. The supervisor kills and reaps only
  the owned worker on a hard stall (30 s per proof case, 60 s per local program).
  A caller that abandons an outstanding ticket must be contained by its supervisor.
  Close releases every outstanding owned COM ref separately, checks Neptune
  tables and the final device Release result. Teardown failure forbids reopening.
  The FD-set checks in tests are additional observations, not GPU heap telemetry.

Scope is partial HOST-002/003/005/006/008/009, MEM-002/007/008/009,
VRAM-002/004. No change to v0.4 provider choice, WDDM, WAN, VRAM residency,
TDR, PHASE-007/016 or hardware gates.

For the separate client and host processes see [local IPC](https://github.com/SpanFabric/platform/blob/main/local/README.md).
