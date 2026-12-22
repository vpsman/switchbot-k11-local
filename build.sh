#!/usr/bin/env bash
# Build in a private temporary directory. Never mount, flash, or contact a device.
set -euo pipefail
umask 077
if [[ $# != 1 || ! -f $1 ]]; then
    echo "Usage: ./build.sh /path/to/ota-all-SY-1142-1.1.116.260508.img" >&2
    exit 2
fi
input=$(realpath -- "$1")
repo=$(cd -- "$(dirname -- "$0")" && pwd)
zip=K11-Plus-LOCAL-1.1.116-APP-ONLY-USB.zip
out="$repo/dist/$zip"
for tool in python3 rustc sha256sum md5sum cmp unsquashfs mksquashfs qemu-aarch64; do
    command -v "$tool" >/dev/null || { echo "Missing $tool" >&2; exit 1; }
done
export QEMU="$(command -v qemu-aarch64)"
export PYTHONDONTWRITEBYTECODE=1
unset SOURCE_DATE_EPOCH
work=$(mktemp -d)
work=$(realpath -- "$work")
trap 'rm -rf -- "$work"' EXIT
export ROOTFS="$work/rootfs"
mkdir "$work/tools"
cp "$repo"/tools/*.{rs,py} "$work/tools/"
cd "$work"
cp -- "$input" stock.img
echo 'd32d271848d9658c260216b3066b09308ae6b1cca7b02560171314047c2b2b6f  stock.img' | sha256sum --check
python3 -c 'import unicorn'
python3 tools/check_history.py
python3 - <<'PY'
from pathlib import Path
import zipfile
with zipfile.ZipFile("stock.img") as z:
    Path("tools/stock.img").write_bytes(z.read("06_app_update.img"))
    root = z.read("07_rootfs_update.img").split(b"\n", 10)[10]
    if not root.startswith(b"hsqs"):
        raise ValueError("Unexpected root filesystem")
    Path("root.sqfs").write_bytes(root)
PY
# Extract the read-only system tools for the ARM64 rehearsal. No device nodes needed.
unsquashfs -processors 2 -no-progress -d "$ROOTFS" root.sqfs usr/bin usr/lib usr/sbin/init lib lib64 bin
cd tools
echo 'fd17d853b5144c23d3ff2ec9bf58b1ec9f87da3451ecc94fee4264a1afea0059  stock.img' | sha256sum --check
unsquashfs -processors 2 -no-progress -pf stock.pf -o 155 stock.img
rustc --edition 2021 -Dwarnings -O local.rs -o local
./local stock.pf candidate.pf
fs=K11-1.1.116-local-app-lab.sqfs
mksquashfs - "$fs" -pf candidate.pf -noappend -processors 2 -no-progress -comp xz -b 131072 -mkfs-time 1778212627 -quiet
unsquashfs -processors 2 -no-progress -pf readback.pf "$fs"
cmp candidate.pf readback.pf
python3 verify.py "$fs"
rustc --edition 2021 -Dwarnings -O package.rs -o pack
./pack
python3 package_test.py
python3 app_usb_rehearsal.py
cd "$work"
echo "6e2e9cfac621d8ebbea958083be04965c61097d8c23ee00001860e6298e8a8c3  $zip" | sha256sum --check
mkdir -p -- "$repo/dist"
if [[ ! -e "$out" && ! -L "$out" ]]; then
    # Stage on the destination filesystem so a failed copy never exposes a partial ZIP.
    (
        staged=$(mktemp -- "$repo/dist/.$zip.XXXXXXXX")
        trap 'rm -f -- "$staged"' EXIT
        cp -- "$zip" "$staged"
        cmp "$zip" "$staged"
        mv -nT -- "$staged" "$out"
    )
fi
if [[ ! -f "$out" || -L "$out" ]]; then
    echo "Expected a regular output file at $out" >&2
    exit 1
fi
cmp "$zip" "$out"
echo "Verified $out"
