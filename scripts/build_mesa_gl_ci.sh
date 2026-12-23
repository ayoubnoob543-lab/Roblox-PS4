#!/usr/bin/env bash
# Build the WinePS4-specific Mesa stack: RADV + Zink + static EGL.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
KIT="$HOME/ps4-kit"
PSB="${PSB:-$HOME/ps4kit-build}"
OUT="$HOME/wineps4-build"
WINEPS4="$ROOT/vendor/WinePS4"
OPENORBIS="${OPENORBIS:-/opt/pacbrew/ps4/openorbis}"
JOBS="${JOBS:-2}"
export PSB OPENORBIS JOBS
source "$KIT/toolchain/env.sh"

fail() { echo "WinePS4 Mesa build: $*" >&2; exit 2; }
mkdir -p "$OUT/src" "$OUT/logs"
test -s "$PSB/sysroot/lib/libc++.a" || fail "seeded libc++ missing"
test -s "$PSB/sysroot/lib/libz.a" || fail "seeded zlib missing"
test -s "$OPENORBIS/link.x" || fail "OpenOrbis linker script missing"

# Seed Mesa at the exact kit tag and apply its 35 pinned PS4 patches. Mesa 26.0.8's
# generic qsort_s probe can false-positive with OpenOrbis headers (the C probe accepts an
# implicit declaration, while the C++ consumer correctly rejects it); omit that unavailable
# API for this target before Meson generates HAVE_QSORT_S.
BASE="$PSB/src/mesa"
if [[ ! -d "$BASE/.git" ]]; then
  git clone -q --no-checkout https://gitlab.freedesktop.org/mesa/mesa.git "$BASE"
  git -C "$BASE" fetch -q origin "refs/tags/mesa-26.0.8:refs/tags/mesa-26.0.8"
  git -C "$BASE" checkout -q -b ps4-kit mesa-26.0.8
  git -C "$BASE" -c user.name=ps4-kit -c user.email=ps4-kit@localhost am -q "$KIT"/gpu/mesa-patches/*.patch
fi
python3 - "$BASE/meson.build" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
needle = "  'qsort_s': '',"
marker = "  # PS4: qsort_s probe disabled; OpenOrbis does not declare it."
if s.count(needle) == 1:
    p.write_text(s.replace(needle, marker, 1))
elif marker in s:
    pass
else:
    raise SystemExit(f"expected one qsort_s feature probe in {p}, found {s.count(needle)}")
PY
if ! git -C "$BASE" log --format=%s | grep -Fq "PS4: do not probe qsort_s"; then
  git -C "$BASE" add meson.build
  git -C "$BASE" -c user.name="WinePS4 CI" -c user.email="wineps4-ci@users.noreply.github.com" commit -m "PS4: do not probe qsort_s absent from OpenOrbis headers"
fi
# This creates the exact cross file, libdrm headers and host Meson environment consumed below.
bash "$KIT/gpu/build-mesa.sh"

SRC="$OUT/src/mesa-gl"
test "$(git -C "$BASE" branch --show-current)" = "ps4-kit" || fail "ps4-kit Mesa branch is not checked out"
if [[ ! -d "$SRC/.git" ]]; then
  git -C "$BASE" worktree add -b wineps4-gl "$SRC" ps4-kit
fi
test "$(git -C "$SRC" branch --show-current)" = "wineps4-gl" || fail "WinePS4 Mesa worktree has wrong branch"

# The OpenCE PS4 Zink series provides the app-owned Vulkan entry and headless kopper
# surface; OrbisWeb's pinned Wisp patch supplies static EGL and PS4 lifetime/thread fixes.
OPEN_CE_COMMIT="dcf1b836085829999a004afef86bb3c45d361642"
ORBISWEB_COMMIT="fe99bc0cc7aa9cd86466762413559357101c5888"
OPEN_CE_PATCH="$RUNNER_TEMP/mesa-opence.patch"
ORBISWEB_PATCH="$RUNNER_TEMP/wisp-egl.patch"
curl -fL --retry 4 --retry-all-errors --connect-timeout 30 --max-time 900 \
  --proto '=https' --tlsv1.2 -o "$OPEN_CE_PATCH" \
  "https://raw.githubusercontent.com/iHaiDeeZ/OpenCE-PS4/$OPEN_CE_COMMIT/patches/mesa-opence.patch"
curl -fL --retry 4 --retry-all-errors --connect-timeout 30 --max-time 900 \
  --proto '=https' --tlsv1.2 -o "$ORBISWEB_PATCH" \
  "https://raw.githubusercontent.com/iHaiDeeZ/OrbisWeb/$ORBISWEB_COMMIT/patches/mesa/wisp-egl-uncommitted.patch"
test "$(git hash-object "$OPEN_CE_PATCH")" = "a12840abbc262f8a99c314147a7afecd5c8e3a10" || fail "OpenCE patch blob does not match pinned revision"
test "$(git hash-object "$ORBISWEB_PATCH")" = "c7423783daea0c3c149922ba9493174b8ec76bd4" || fail "OrbisWeb patch blob does not match pinned revision"

if ! git -C "$SRC" log --format=%s | grep -Fq "PS4: Zink for OpenGL"; then
  FILTERED_OPEN_CE_PATCH="$RUNNER_TEMP/mesa-opence-filtered.patch"
  python3 - "$OPEN_CE_PATCH" "$FILTERED_OPEN_CE_PATCH" <<'PY'
from pathlib import Path
import re, sys
source = Path(sys.argv[1]).read_text()
parts = re.split(r"(?=^From [0-9a-f]{40} Mon Sep 17 00:00:00 2001$)", source, flags=re.M)
if parts and not parts[0].strip():
    parts = parts[1:]
if len(parts) != 4:
    raise SystemExit(f"expected four OpenCE Mesa commits, found {len(parts)}")
subjects = [re.search(r"^Subject: (.*)$", part, re.M).group(1) for part in parts]
if not ("[PATCH 3/4] SSBU: the shader cache's folder read" in subjects[2]):
    raise SystemExit(f"unexpected OpenCE commit 3: {subjects[2]}")
# ps4-kit commits 0024/0025 already provide the same cache/index/getenv/flock changes;
# reapplying OpenCE's commit 3 conflicts with those exact pinned patches, so keep 1, 2 and 4.
Path(sys.argv[2]).write_text(parts[0] + parts[1] + parts[3])
PY
  git -C "$SRC" -c user.name="WinePS4 CI" -c user.email="wineps4-ci@users.noreply.github.com" am "$FILTERED_OPEN_CE_PATCH"
fi
if ! git -C "$SRC" apply --reverse --check "$ORBISWEB_PATCH" >/dev/null 2>&1; then
  git -C "$SRC" apply --check "$ORBISWEB_PATCH" || fail "OrbisWeb EGL patch does not apply to the pinned Mesa/Zink base"
  git -C "$SRC" apply "$ORBISWEB_PATCH"
  git -C "$SRC" add -A
  git -C "$SRC" -c user.name="WinePS4 CI" -c user.email="wineps4-ci@users.noreply.github.com" \
    commit -m "PS4: static EGL and Zink lifetime fixes from OrbisWeb"
fi

# WinePS4's own source tree is pinned as a submodule; its build script verifies every
# archive and target library required by app/CMakeLists.txt.
bash "$WINEPS4/scripts/build-mesa-gl.sh"

B="$OUT/build/mesa-gl"
required=(
  src/amd/vulkan/libvulkan_radeon.a
  src/amd/common/libamd_common.a
  src/amd/compiler/libaco.a
  src/amd/addrlib/libaddrlib.a
  src/compiler/spirv/libvtn.a
  src/compiler/nir/libnir.a
  src/compiler/libcompiler.a
  src/util/libxmlconfig.a
  src/util/libmesa_util.a
  src/util/libmesa_util_simd.a
  src/util/libmesa_util_clflush.a
  src/util/libmesa_util_clflushopt.a
  src/util/libparson.a
  src/util/blake3/libblake3.a
  src/c11/impl/libmesa_util_c11.a
  src/egl/libEGL.a
  src/gallium/targets/dri/libgallium-26.0.8.a
  src/gallium/drivers/zink/libzink.a
  src/gallium/auxiliary/libgallium.a
  src/gallium/auxiliary/pipe-loader/libpipe_loader_static.a
  src/gallium/winsys/sw/null/libws_null.a
  src/gallium/winsys/sw/wrapper/libwsw.a
  src/gallium/winsys/sw/dri/libswdri.a
  src/gallium/auxiliary/libgalliumvl.a
  src/mesa/libmesa.a
  src/mesa/libmesa_sse41.a
  src/mesa/glapi/glapi/libglapi_bridge.a
  src/mesa/glapi/shared-glapi/libglapi.a
  src/compiler/glsl/libglsl.a
  src/compiler/glsl/glcpp/libglcpp.a
  src/loader/libloader.a
)
for lib in "${required[@]}"; do test -s "$B/$lib" || fail "missing Mesa library: $lib"; done
test -s "$B/src/vulkan/util/libvulkan_util.a" || fail "missing libvulkan_util.a"
test -s "$B/src/vulkan/runtime/libvulkan_lite_runtime.a" || fail "missing libvulkan_lite_runtime.a"

{
  echo "WinePS4=31372f9397eb0207627c88df238af9351d358bd5"
  echo "ps4-kit=d01df4b0c847c3a004299f5f52cc0f721ec29d56"
  echo "OpenCE-PS4=$OPEN_CE_COMMIT (commits 1,2,4; commit 3 supplied by ps4-kit 0025)"
  echo "OpenCE_Mesa_patch_blob=a12840abbc262f8a99c314147a7afecd5c8e3a10"
  echo "OrbisWeb=$ORBISWEB_COMMIT"
  echo "OrbisWeb_Mesa_patch_blob=c7423783daea0c3c149922ba9493174b8ec76bd4"
  echo "Mesa_base=mesa-26.0.8 plus ps4-kit/gpu/mesa-patches"
  echo "Build=RADV + Zink + static EGL"
  echo "Target=$PS4_TARGET"
} > "$OUT/MESA-GL-MANIFEST.txt"
tar -czf "$RUNNER_TEMP/wineps4-mesa-gl.tar.gz" -C "$HOME" \
  wineps4-build/src/mesa-gl wineps4-build/build/mesa-gl wineps4-build/MESA-GL-MANIFEST.txt
sha256sum "$RUNNER_TEMP/wineps4-mesa-gl.tar.gz"
echo "WinePS4 RADV + Zink + static EGL built and verified."

# Reproducible Mesa source and patch pins are enforced above.
