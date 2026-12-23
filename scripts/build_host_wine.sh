#!/usr/bin/env bash
# Host-side Wine 11 WoW64 prerequisite only; does not build the PS4 runtime or PKG.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WINE_ROOT="$HOME/wine-ps4-build"
SRC="$WINE_ROOT/src/wine"
BUILD="$WINE_ROOT/build"
PREFIX="$WINE_ROOT/install/wine-wow64"
PATCH="$ROOT/vendor/WinePS4/patches/wine-ps4.patch"
test -s "$PATCH" || { echo "WinePS4 patch missing" >&2; exit 2; }
mkdir -p "$WINE_ROOT/src" "$BUILD"
if [[ ! -d "$SRC/.git" ]]; then git clone --branch wine-11.0 --depth 1 https://gitlab.winehq.org/wine/wine.git "$SRC"; fi
# Detect the patch by reverse-applicability, not by an assumed commit subject.
if git -C "$SRC" apply --reverse --check "$PATCH" >/dev/null 2>&1; then
  echo "WinePS4 patch already applied"
else
  git -C "$SRC" -c user.name="WinePS4 CI" -c user.email="ci@users.noreply.github.com" am "$PATCH"
fi
cd "$BUILD"
if [[ ! -f config.status ]]; then
# WinePS4\x27s host-side Vulkan frame copy uses _mm_shuffle_epi8 (SSSE3). Keep the\n# feature enabled in the host build so GCC does not reject that intrinsic.\n  CFLAGS="${CFLAGS:--O2} -mssse3" "$SRC/configure" --enable-archs=i386,x86_64 --prefix="$PREFIX" \\\n    --without-x --without-wayland --without-freetype --without-gstreamer \
    --without-pulse --without-alsa --without-oss --without-cups --without-dbus \
    --without-sane --without-krb5 --without-gphoto --without-opencl --without-pcap \
    --without-usb --without-v4l2 --without-netapi --without-gnutls --without-sdl \
    --without-udev --without-capi --without-pcsclite --without-ffmpeg \
    --without-opengl --without-fontconfig
fi
make -j"${WINE_BUILD_JOBS:-2}"
make install
WINEPREFIX="$WINE_ROOT/prefix-wow64" "$PREFIX/bin/wine" wineboot --init
test -x "$PREFIX/bin/wine"
test -f "$WINE_ROOT/prefix-wow64/system.reg"
test -d "$PREFIX/lib/wine/x86_64-windows"
test -d "$PREFIX/lib/wine/i386-windows"
echo "Host Wine 11 WoW64 stage completed; PS4-side toolchain/runtime is not built."
