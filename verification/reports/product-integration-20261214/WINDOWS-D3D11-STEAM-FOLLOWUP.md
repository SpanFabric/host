# Windows D3D11 and Steam follow-up

The local SGIP profile exposes a test client and no Windows D3D11
adapter. The pinned DXVK tree documents Wine DLL integration and
Steam Play. SpanGPU uses the Linux native DXVK ABI through Neptune.
The two interfaces need separate execution evidence.

1. Establish an authorized, unchanged offline D3D11 executable with
   a fixed hash and deterministic scene or a tolerant image oracle.
   Run its normal Windows entry point and capture adapter LUID, loaded
   D3D11/DXGI modules, feature level, present events and frames. This
   establishes a local baseline with the installed Windows adapter.
2. With a supported Windows-facing SpanGPU adapter or integration
   in place, run those same executable bytes. Record adapter selection
   and verify texture, buffer, shader and Draw commands on the actual
   SpanGPU channel. Correlate backend completion and returned pixels
   with the application's locally presented frames. Compare the
   baseline, an intentionally disconnected host and a restarted host.
3. For Steam, use an authorized installed offline single-player D3D11
   title with a repeatable scene. First record whether the normal Steam
   launch reaches the unmodified executable. Then verify adapter
   identity, the same request-to-present trace, and actual frame
   output. An already running Steam client establishes availability
   only. Steam Play with upstream Wine DXVK would be a separate control
   and uses normal supported configuration. Keep existing application
   files, DRM and anti-cheat intact.
4. Repeat with a qualified physical GPU backend, binding host device
   UUID, queue and rendering outcome to the application run. Keep
   provider eligibility and device access separate from application
   compatibility.

Evidence observed on 2026-12-15: Steam client process existed in the
local standard installation. No D3D11 executable was launched through
SpanGPU. The earliest technical gap is the Windows-facing adapter and
request/presentation integration. Local SGIP tests cover only the
backend path used by the experimental proof client.
