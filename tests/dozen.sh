#!/bin/bash
# Optional WSL diagnostic only. Hash from the signed Noble PPA index on 2026-12-12.
# No source registration, package installation, ICD override outside the child or version spoofing.
set -euo pipefail
mkdir dzn
cd dzn
curl -fsSL 'https://ppa.launchpadcontent.net/kisak/kisak-mesa/ubuntu/pool/main/m/mesa/mesa-vulkan-drivers_26.3.2~kisak1~n_amd64.deb' > mesa.deb
apt-get download libdisplay-info1=0.1.1-2build1
sha256sum -c - <<'HASH'
065c8fc26db493c115feb8cc4de0cbcce3cd8564097667b6a9557da5c6b32d2f  mesa.deb
a3bfce18d53aa9d635d899f1f555e84bbbf2c859d80cef3b4eb1c36b2c772026  libdisplay-info1_0.1.1-2build1_amd64.deb
HASH
dpkg-deb -x mesa.deb local
dpkg-deb -x libdisplay-info1_0.1.1-2build1_amd64.deb local
python3 - <<'PY'
import json
from pathlib import Path
p=Path("local/usr")
d=json.loads((p/"share/vulkan/icd.d/dzn_icd.json").read_bytes())
d["ICD"]["library_path"]=str((p/"lib/x86_64-linux-gnu/libvulkan_dzn.so").resolve(strict=True))
Path("dzn.json").write_text(json.dumps(d))
PY
