#!/bin/bash
# Unpack the user's FM4 Disc 1 (.7z -> ISO -> files) and check default.xex against the releases
# fm4-static-recomp supports. Run on the build server. Usage: prepare-game.sh ARCHIVE.7z
# Output: ~/fm4-switch/game/disc1 (the extracted disc). Game files never leave the build machine.
set -euo pipefail
P=$HOME/fm4-switch
ARCHIVE=$(realpath "$1")
WORK=$P/game
mkdir -p "$WORK/iso"

if ! ls "$WORK"/iso/*.iso >/dev/null 2>&1; then
  podman run --rm -v "$WORK:$WORK:Z" -v "$ARCHIVE:/in.7z:ro,Z" -w "$WORK/iso" localhost/fm4-host-tools \
    7z x -y /in.7z
fi
ISO=$(ls "$WORK"/iso/*.iso | head -1)
echo "ISO: $ISO"

if [ ! -f "$WORK/disc1/default.xex" ]; then
  # Pure-Python XDVDFS reader from masseffect-nx (no game-specific code in it).
  python3 -I "$P/upstream/masseffect-nx/tools/extract_iso.py" "$ISO" -o "$WORK/disc1"
fi

python3 -I - "$WORK/disc1/default.xex" "$P/upstream/fm4-static-recomp/config/supported-discs.json" <<'EOF'
import hashlib, json, sys
xex, table = sys.argv[1], json.load(open(sys.argv[2]))
digest = hashlib.sha256(open(xex, "rb").read()).hexdigest().upper()
for release in table["disc1"]["releases"]:
    for f in release["files"]:
        if f["path"].lower() == "default.xex" and f["sha256"].upper() == digest:
            print(f"default.xex: {release['name']} (code image {release['code_image']})")
            sys.exit(0)
print(f"default.xex {digest}: not a supported release", file=sys.stderr)
sys.exit(1)
EOF
