#!/bin/bash
# Build a Switch NRO on the LAN build server from the laptop's source trees, then bring the NRO and
# ELF back. The server has its own ~/fm4-switch with the toolchain, Mesa and podman images; this only
# syncs the sources that change (SDK, game recomp incl. .local/generated analysis, tools).
# Usage: fm4-server-build.sh OUT_NAME   (e.g. fm4-nx-audio; the server builds into out/OUT_NAME and
#        the result lands in the laptop's out/OUT_NAME-srv/, frozen as fm4_static_recomp-<hash8>.nro)
# One build at a time on the server: it takes the server's ~/fm4-switch/.build.lock.
set -euo pipefail
[ -f "$(dirname "$0")/local.env" ] && . "$(dirname "$0")/local.env"
SERVER=${FM4_SERVER:?set FM4_SERVER (tools/local.env, see local.env.example)}
NAME=${1:?usage: fm4-server-build.sh OUT_NAME}
L=$HOME/Projects/fm4-switch
R=fm4-switch
JOBS=${JOBS:-10}

# shortcut: build outputs (out/) inside the source trees are skipped, so the server keeps its own
# host codegen binary (shiftglue-sdk/out/linux-amd64); rebuild that there by hand if the codegen changes.
# The generated recomp code stays the server's own: the server's codegen reruns when the analysis TOML
# changes, and syncing the laptop's (possibly stale) copy over it dropped new hooks from builds
# (default once, then the XMediaFacade WMV hooks): none of .local/generated/ is synced.
for tree in upstream/shiftglue-sdk upstream/fm4-static-recomp tools; do
  rsync -a --delete --exclude out/ --exclude .git/ --exclude docs/ \
    --exclude /.local/generated/ \
    "$L/$tree/" "$SERVER:$R/$tree/"
done

ssh "$SERVER" "cd ~/$R && flock .build.lock env FM4_NX_OUT=\$HOME/$R/out/$NAME JOBS=$JOBS ${FM4_NX_MESA:+FM4_NX_MESA=$FM4_NX_MESA} \
  tools/fm4-switch-build.sh > out/$NAME.server-build.log 2>&1; echo build-exit=\$? >> out/$NAME.server-build.log; \
  tail -3 out/$NAME.server-build.log"

DEST=$L/out/$NAME-srv
mkdir -p "$DEST"
rsync -a "$SERVER:$R/out/$NAME/fm4_static_recomp.nro" "$DEST/"
# The unstripped ELF has no extension on the server.
rsync -a "$SERVER:$R/out/$NAME/fm4_static_recomp" "$DEST/fm4_static_recomp.elf"
H=$(sha256sum "$DEST/fm4_static_recomp.nro" | cut -c1-8)
cp -p "$DEST/fm4_static_recomp.nro" "$DEST/fm4_static_recomp-$H.nro"
cp -p "$DEST/fm4_static_recomp.elf" "$DEST/fm4_static_recomp-$H.elf"
echo "NRO $DEST/fm4_static_recomp-$H.nro ($(stat -c %s "$DEST/fm4_static_recomp-$H.nro") bytes)"
