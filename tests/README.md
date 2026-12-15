# UP003-R1 | Linux host experiment only

For the 2026-12-13 shared host API and software entry point see ../README.md.
The original cloud archive remains bound to its own earlier tree.
The following describes the 2026-12-12 experiment and retained proof cases. This local test uses the scoped experiment authorization. No upstream
adoption, migration, gate, WDDM choice, GPU offering or owner status changes.
See docs/governance/13-reports/next-functional-slice.md and architecture-review.md.
The stock-client and vendor-cooperation alternatives stay open.

## Inputs and replay

Use the trusted registered Git worktree with its preserved legacy objects. Export
the three historical inputs with Windows Git to a fresh temporary directory if
the original inputs in the report are unavailable. historical.py takes one new
directory and the path to the historical docs Git store and reports the invalid historical transition. The report's legacy/
files are exact object bytes, checked again by source_audit.py. Run this from
the checkout in Linux x86_64 (WSL via wsl.exe on Windows), Ubuntu 24.04 with
GCC/G++ 13.3, Python 3.12, Git, libepoxy-dev, pkg-config, Vulkan loader,
authenticated Ubuntu package lists and HTTPS access. Only use trusted controlled
hosts and build roots. Package versions and tool hashes are exact. No sudo.

~~~bash
set -eu
repo=$PWD
legacy=$repo/verification/reports/up003-r1/20261212/legacy
build=$(mktemp -d /var/tmp/spangpu-r1.XXXXXXXX)
cd "$build"
bash "$repo/tests/prepare.sh" "$legacy"
runner=$repo/tests/run_neptune_gpu_proof.py
tools/usr/bin/vulkaninfo --summary
# Use actual 32 lowercase hex digits without dashes from the intended ICD.
python3 -B "$runner" --base . --legacy "$legacy" --attempt diagnostic-01 \
  --profile cpu --uuid 6d65736132352e322e382d3075627500 \
  --icd /usr/share/vulkan/icd.d/lvp_icd.json
~~~

For the WSL diagnostic, optionally run bash "$repo/tests/dozen.sh" in
that fresh build directory. This unpacks a single pinned Mesa build locally
with libdisplay-info1. It does not configure a repository or install a driver.
The original PPA index used the Launchpad kisak-mesa key
EB8B81E14DA65431D7504EA8F63F0F2B90935439. URLs and versions may expire.
Never substitute another package or override the advertised API version.

~~~bash
libs="$PWD/dzn/local/usr/lib/x86_64-linux-gnu:/usr/lib/wsl/lib"
LD_LIBRARY_PATH="$libs" VK_DRIVER_FILES="$PWD/dzn/dzn.json" tools/usr/bin/vulkaninfo --summary
python3 -B "$runner" --base . --legacy "$legacy" --attempt device-01 \
  --profile hardware --uuid 1fe6da2db8aa49d785ebe3a60608d944 \
  --icd "$PWD/dzn/dzn.json" --library-path "$libs"
~~~

The example UUIDs belong only to the observed machine. On an authorized Linux
graphics runner use its own trusted ICD and UUID. No library override is needed
for a native installed driver. First require a real Vulkan 1.3 graphics queue,
DXVK device feature checks and a permitted service context. A virtual or shared
profile needs concrete physical backing and rights evidence. For any acceptance
claim also require an exclusive test lease, environment fingerprint, clean/reset
checks, out-of-band recovery, off-machine evidence and independent reproduction
per INV-033. This script issues no hardware verdict. Exit 0 means only the
specified observations matched. A rejected preflight or partial series must
retain its files and a fresh attempt path must be used after remediation.

## Scope of observation

- Renderer 111a6d89 from utmapp/virglrenderer with original generated protocol.
  link_proof.py consumes the exact internal objects built by Meson. There is no
  public export of the internal object table. DXVK Native 2.7.1 at osy/dxvk
  e3386161 with six pinned recursive gitlinks supplies real libdxvk_d3d11 and
  libdxvk_dxgi. Do not substitute Wine or a stock ABI. The shared-resource header
  is present. No cross-process sharing or external memory operation is tested.
- The Neptune loader resolves D3D11CreateDevice (native Linux calling convention,
  SDK 7, FL 11_0). The shared host core creates the 64x64 Texture2D and view via that device.
  Borrowed context/view IDs are looked up in npt_context. Only ClearRenderTargetView
  traverses the actual generated COM decoder via npt_context_submit_cmd. Creation,
  staging copy, query and Map use direct methods on the very same backend. There is
  no remote transport, fabricated guest, Windows GPUVA or presentation proof.
- IDXGIVkInteropDevice returns the selected physical device and submission queue.
  Identity is checked before texture submission. The strict software control,
  missing library and wrong expected UUID fail closed. No fallback counts.
  Two independent green/red pairs surround omission, injected single busy Map
  and withheld event observation. Blue must survive the omitted command.
  Every child has its own new texture, staging resource, query and process.
  No resource IDs cross attempts. The deadline bounds GetData and nonblocking Map.
  A 30 second process guard terminates only the owned child if a call stalls.
  A timeout injection withholds an actual completion. It does not inject GPU loss.
- Each packed file contains 16,384 bytes. Compare against fixed RGBA bytes, never
  row padding. The two textures are 32 KiB of logical pixels. The 64 MiB proof
  resource ceiling covers harness-owned resources, not internal driver heaps.
  Device final COM count and FD set must return to baseline. A driver-held FD
  delta remains a failed teardown even if the OS reclaims it on child exit.
- Inspect started/result/config JSON, raw stdout, loader stderr and packed data.
  Hashes bind the two observed matching builds. Other compiler outputs need
  fresh review. Library resolution and post-run file hashes assume a trusted
  filesystem, loader and OS without concurrent replacement. They are no attestation
  against a malicious driver. Static use of upstream code and the MIT, Apache,
  zlib and bundled notices need review before redistribution. No binary shipping.

Run python -B -m unittest discover -s tests/verification -p 'test_up003*.py' -v
from the repository root. Original runs remain on the staging source commit 118a2a83 in the docs Git store.
