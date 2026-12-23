#!/usr/bin/env bash
# Build the upstream WinePS4 v01.31 standalone PKG from fully prepared prerequisites.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WINEPS4_DIR="${WINEPS4_DIR:-$ROOT/vendor/WinePS4}"
EXPECTED_COMMIT="31372f9397eb0207627c88df238af9351d358bd5"
VERSION="01.31"
fail() { echo "WinePS4 build preflight: $*" >&2; exit 2; }
[[ -f "$WINEPS4_DIR/app/build.sh" && -f "$WINEPS4_DIR/app/package.sh" ]] || fail "submodule missing; initialize recursive submodules"
actual_commit="$(git -C "$WINEPS4_DIR" rev-parse HEAD)"
[[ "$actual_commit" == "$EXPECTED_COMMIT" ]] || fail "expected $EXPECTED_COMMIT, found $actual_commit"
[[ "$(uname -s)" == "Linux" ]] || fail "use Ubuntu or WSL"
KIT="$HOME/ps4-kit"
HOSTWINE="$HOME/wine-ps4-build/install/wine-wow64"
PREFIX="$HOME/wine-ps4-build/prefix-wow64"
DXVK="$HOME/wineps4-build/dxvk-3.1.1"
ADDONS="$HOME/wineps4-build/addons"
[[ -f "$KIT/toolchain/env.sh" ]] || fail "missing ps4-kit toolchain at $KIT"
[[ -d "$HOME/ps4kit-build/sysroot" ]] || fail "missing prepared ps4-kit sysroot; see docs/BUILDING.md"
[[ -d "$HOSTWINE/lib/wine/x86_64-windows" && -d "$HOSTWINE/lib/wine/i386-windows" ]] || fail "missing host Wine WoW64"
[[ -f "$PREFIX/system.reg" ]] || fail "missing Wine prefix"
[[ -f "$DXVK/x64/d3d11.dll" && -f "$DXVK/x32/d3d11.dll" ]] || fail "missing DXVK 3.1.1"
for addon in wine-mono-10.4.1 wine-gecko-2.47.4-x86 wine-gecko-2.47.4-x86_64 mono-support-10.4.1; do [[ -d "$ADDONS/$addon" ]] || fail "missing $ADDONS/$addon"; done
[[ -f "$WINEPS4_DIR/app/media/system.reg" ]] || fail "missing generated app/media/system.reg"
[[ -f "$WINEPS4_DIR/tests/hello.exe" && -f "$WINEPS4_DIR/tests/hello32.exe" ]] || fail "missing WinePS4 test executables"
(
 cd "$WINEPS4_DIR"
 WINEPS4_VERSION="$VERSION" bash app/build.sh all
 WINEPS4_VERSION="$VERSION" bash app/package.sh
)
pkg="$WINEPS4_DIR/out/WinePS4-v$VERSION.pkg"
[[ -s "$pkg" ]] || fail "upstream package script did not create $pkg"
mkdir -p "$ROOT/dist"
cp "$pkg" "$ROOT/dist/WinePS4-v$VERSION.pkg"
sha256sum "$ROOT/dist/WinePS4-v$VERSION.pkg"
echo "Created standalone upstream WinePS4 PKG: dist/WinePS4-v$VERSION.pkg"
