#!/usr/bin/env bash
# Host-side Wine 11 WoW64 prerequisite only; does not build the PS4 runtime or PKG.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WINE_ROOT="$HOME/wine-ps4-build"
SRC="$WINE_ROOT/src/wine"
BUILD="$WINE_ROOT/build/wine-wow64"
PREFIX="$WINE_ROOT/install/wine-wow64"
PATCH="$ROOT/vendor/WinePS4/patches/wine-ps4.patch"
test -s "$PATCH" || { echo "WinePS4 patch missing" >&2; exit 2; }
mkdir -p "$WINE_ROOT/src" "$BUILD"
if [[ ! -d "$SRC/.git" ]]; then git clone --branch wine-11.0 --depth 1 https://gitlab.winehq.org/wine/wine.git "$SRC"; fi
# git apply --reverse cannot reliably detect a multi-commit mail series in forward
# order. Compare every patch subject with the source history, and reject partial series.
mapfile -t PATCH_SUBJECTS < <(sed -nE 's/^Subject: \[PATCH[^]]*\] (.*)$/\1/p' "$PATCH")
(( ${#PATCH_SUBJECTS[@]} > 0 )) || { echo "WinePS4 patch series has no subjects" >&2; exit 2; }
APPLIED_PATCHES=0
for subject in "${PATCH_SUBJECTS[@]}"; do
  if git -C "$SRC" log --format=%s | grep -Fq -- "$subject"; then
    ((APPLIED_PATCHES+=1))
  fi
done
if (( APPLIED_PATCHES == ${#PATCH_SUBJECTS[@]} )); then
  echo "WinePS4 patch series already applied (${APPLIED_PATCHES}/${#PATCH_SUBJECTS[@]})"
elif (( APPLIED_PATCHES == 0 )); then
  git -C "$SRC" -c user.name="WinePS4 CI" -c user.email="ci@users.noreply.github.com" am "$PATCH"
else
  echo "Partial WinePS4 patch series in cached source: ${APPLIED_PATCHES}/${#PATCH_SUBJECTS[@]}" >&2
  exit 2
fi

# WinePS4 targets the PS4's BSD-derived system, where sockaddr_un has sun_len.
# The host prerequisite is built on Ubuntu/Linux, where that member does not exist.
# Keep this compatibility adjustment in the host build tree only; do not alter PS4 sources.
AUDIO_SRC="$SRC/dlls/wineps4.drv/audio.c"
python3 - "$AUDIO_SRC" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
bsd_line = "    addr.sun_len = sizeof(addr);"
guarded = "#ifdef HAVE_STRUCT_SOCKADDR_UN_SUN_LEN\n" + bsd_line + "\n#endif"
if guarded in source:
    print("Host audio sockaddr_un portability guard already present")
elif source.count(bsd_line) == 1:
    path.write_text(source.replace(bsd_line, guarded, 1))
    print("Applied Linux host guard for sockaddr_un.sun_len")
else:
    raise SystemExit(
        f"Expected exactly one unguarded sun_len assignment in {path}; "
        f"found {source.count(bsd_line)}. Refusing an ambiguous edit."
    )
PY

# The host Wine prefix is only a build prerequisite; it is not the PS4 runtime.
# WinePS4's patched display driver normally links against ps4-kit's PS4-only
# shared-memory and Vulkan window hooks. Provide host-only fallbacks and compile
# the driver in WINEPS4_LITE mode so this Linux prerequisite has no PS4 SDK link.
HOST_DRIVER_SRC="$SRC/dlls/wineps4.drv/ps4drv_main.c"
python3 - "$HOST_DRIVER_SRC" <<'PY'
from pathlib import Path
import sys

path = Path(sys.argv[1])
source = path.read_text()
marker = "/* WINEPS4_HOST_BUILD_STUBS */"
if marker in source:
    print("Host-only ps4-kit link stubs already present")
else:
    stubs = r"""

/* WINEPS4_HOST_BUILD_STUBS
 * Host-only: this Wine install creates a Linux prefix, not a PS4 runtime.
 * Returning -1 makes WinePS4's frame path use its existing socket fallback.
 */
#ifdef WINEPS4_HOST_BUILD
int ps4_named_shm( const char *name, unsigned long long size )
{
    (void)name;
    (void)size;
    return -1;
}

void ps4_named_shm_unlink( const char *name )
{
    (void)name;
}
#endif
"""
    path.write_text(source + stubs)
    print("Added host-only PS4 shared-memory link fallbacks")
PY

cd "$BUILD"
if [[ ! -f config.status ]]; then
  # WinePS4's host-side Vulkan frame copy uses _mm_shuffle_epi8 (SSSE3).
  # Enable SSSE3 so GCC accepts the intrinsic in the host driver build.
  CFLAGS="${CFLAGS:--O2} -mssse3 -DWINEPS4_LITE -DWINEPS4_HOST_BUILD" "$SRC/configure" --enable-archs=i386,x86_64 --disable-tests --prefix="$PREFIX" \
    --without-x --without-wayland --without-freetype --without-gstreamer \
    --without-pulse --without-alsa --without-oss --without-cups --without-dbus \
    --without-sane --without-krb5 --without-gphoto --without-opencl --without-pcap \
    --without-usb --without-v4l2 --without-netapi --without-gnutls --without-sdl \
    --without-udev --without-capi --without-pcsclite --without-ffmpeg \
    --without-opengl --without-fontconfig
fi
make -j"${WINE_BUILD_JOBS:-2}"
make install
# Do not reuse a prefix from the Actions cache: regenerate it against this exact installed Wine build.
rm -rf "$WINE_ROOT/prefix-wow64"
mkdir -p "$WINE_ROOT/prefix-wow64"
# Wine 10+ WoW64 uses an explicit wow64 prefix architecture. A win64-only
# prefix can launch 64-bit tools but fails when MSI custom actions start x86 helpers.
WINEARCH=wow64 WINEPREFIX="$WINE_ROOT/prefix-wow64" "$PREFIX/bin/wine" wineboot --init
test -x "$PREFIX/bin/wine"
test -f "$WINE_ROOT/prefix-wow64/system.reg"
test -s "$PREFIX/lib/wine/x86_64-windows/kernel32.dll"
test -s "$PREFIX/lib/wine/i386-windows/kernel32.dll"
WINEPREFIX="$WINE_ROOT/prefix-wow64" WINEDEBUG=-all "$PREFIX/bin/wine" cmd /c ver
# Exercise the 32-bit PE loader directly with Wine's own installed x86 cmd.exe.
# Avoid winegcc here: it is not needed for a loader smoke test and its import-library
# search path is not guaranteed to be configured by the host-only install.
X86_CMD="$PREFIX/lib/wine/i386-windows/cmd.exe"
test -s "$X86_CMD" || { echo "32-bit Wine cmd.exe missing: $X86_CMD" >&2; exit 2; }
file "$X86_CMD" | grep -q 'PE32 executable'
WINEARCH=wow64 WINEPREFIX="$WINE_ROOT/prefix-wow64" WINEDEBUG=-all "$PREFIX/bin/wine" "$X86_CMD" /c ver
"$PREFIX/bin/wineserver" -w
test -d "$PREFIX/lib/wine/x86_64-windows"
test -d "$PREFIX/lib/wine/i386-windows"
echo "Host Wine 11 WoW64 stage completed; PS4-side toolchain/runtime is not built."
