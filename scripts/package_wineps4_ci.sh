#!/usr/bin/env bash
# Integrate the verified host, PS4 media, Mesa and SDK artifacts; build and audit WinePS4 v01.31.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WINEPS4="$ROOT/vendor/WinePS4"
VERSION="${WINEPS4_VERSION:-01.31}"
export WINEPS4_VERSION="$VERSION"
export PSB="${PSB:-$HOME/ps4kit-build}"
export OPENORBIS="${OPENORBIS:-/opt/pacbrew/ps4/openorbis}"
export CLANG_VER=21
export JOBS="${JOBS:-2}"
export WINEPREFIX="$HOME/wine-ps4-build/prefix-wow64"
export WINEARCH=wow64
export WINEDEBUG=-all
export PATH="$HOME/wine-ps4-build/install/wine-wow64/bin:$PATH"
source "$HOME/ps4-kit/toolchain/env.sh"

fail() { echo "WinePS4 package build: $*" >&2; exit 2; }
[[ "$VERSION" == "01.31" ]] || fail "this pipeline is pinned to WinePS4 v01.31"
test -s "$PSB/sysroot/lib/libc++.a" || fail "seeded PS4 libc++ missing"
test -s "$PSB/sysroot/lib/libc++abi.a" || fail "seeded PS4 libc++abi missing"
test -s "$PSB/sysroot/lib/libssl.a" && test -s "$PSB/sysroot/lib/libcrypto.a" || fail "PS4 OpenSSL missing"
test -s "$PSB/sysroot/lib/libz.a" && test -s "$PSB/sysroot/lib/libzstd.a" || fail "PS4 zlib/zstd missing"
test -s "$OPENORBIS/link.x" || fail "OpenOrbis toolchain missing"
test -d "$HOME/wine-ps4-build/src/wine" || fail "host Wine source missing"
test -d "$HOME/wine-ps4-build/build/wine-wow64/include" || fail "host Wine generated headers missing"
test -x "$HOME/wine-ps4-build/install/wine-wow64/bin/winegcc" || fail "host winegcc missing"
test -s "$HOME/wine-ps4-build/prefix-wow64/system.reg" || fail "host Wine prefix missing"
test -s "$HOME/wine-ps4-build/install/wine-wow64/lib/wine/x86_64-windows/kernel32.dll" || fail "host Wine x64 kernel32.dll missing"
test -s "$HOME/wine-ps4-build/install/wine-wow64/lib/wine/i386-windows/kernel32.dll" || fail "host Wine x86 kernel32.dll missing"
WINEPREFIX="$HOME/wine-ps4-build/prefix-wow64" "$HOME/wine-ps4-build/install/wine-wow64/bin/wine" cmd /c ver
"$HOME/wine-ps4-build/install/wine-wow64/bin/wineserver" -w
test -s "$HOME/wineps4-build/freetype/lib/libfreetype.a" || fail "PS4 FreeType missing"
for lib in avformat avcodec avutil swscale swresample; do
  test -s "$HOME/wineps4-build/ffmpeg-media/lib/lib$lib.a" || fail "FFmpeg media lib$lib.a missing"
done
for lib in avformat avcodec avutil swscale; do
  test -s "$HOME/wineps4-build/ffmpeg-img/lib/lib$lib.a" || fail "FFmpeg image lib$lib.a missing"
done
test -s "$HOME/wineps4-build/build/mesa-gl/src/egl/libEGL.a" || fail "WinePS4 static EGL missing"
test -s "$HOME/wineps4-build/build/mesa-gl/src/gallium/drivers/zink/libzink.a" || fail "WinePS4 Zink missing"
test -s "$HOME/wineps4-build/dxvk-3.1.1/x64/d3d11.dll" || fail "DXVK 3.1.1 x64 missing"
test -s "$HOME/wineps4-build/dxvk-3.1.1/x32/d3d11.dll" || fail "DXVK 3.1.1 x32 missing"
mkdir -p "$PSB/logs" "$PSB/host-tools/bin" "$PSB/out"

echo "== Fetch Wine Mono/Gecko and create Mono support package =="
# Patch only the CI checkout of the pinned submodule: verify the copied prefix
# before the MSI installer, and let Wine refresh it once if relocation needs it.
python3 - "$WINEPS4/scripts/fetch-addons.sh" <<'PY'
from pathlib import Path
import sys
p = Path(sys.argv[1])
s = p.read_text()
needle = '    cp -a "$PREFIX" "$tmp"\n    echo disable > "$tmp/.update-timestamp"'
replacement = '''    cp -a "$PREFIX" "$tmp"
    echo disable > "$tmp/.update-timestamp"
    echo "Preflight copied WoW64 Mono prefix at $tmp"
    # Preserve the explicit WoW64 architecture marker while running the MSI.
    # Check both PE loaders before allowing the installer custom actions to run.
    WINEARCH=wow64 WINEPREFIX="$tmp" WINEDEBUG=-all "$WINE/wine" cmd /c ver
    X86_CMD="$WINE/../lib/wine/i386-windows/cmd.exe"
    test -s "$X86_CMD" || { echo "Wine x86 cmd.exe missing: $X86_CMD" >&2; exit 92; }
    file "$X86_CMD" | grep -q 'PE32 executable' || { echo "Wine x86 cmd.exe is not PE32" >&2; exit 92; }
    WINEARCH=wow64 WINEPREFIX="$tmp" WINEDEBUG=-all "$WINE/wine" "$X86_CMD" /c ver
    WINEARCH=wow64 WINEPREFIX="$tmp" "$WINE/wineserver" -w'''
# Build Mono's installer prefix as genuine Win32: its REMOVEUSERINSTALLS
# custom action is a 32-bit executable and fails in the WoW64 prefix here.
needle_prefix = 'PREFIX="$HOME/wine-ps4-build/prefix-wow64"'
replacement_prefix = '''WINE="$HOME/wine-ps4-build/install/wine-wow64/bin"
# Wine 11 is built in WoW64 mode: it cannot create a WINEARCH=win32 prefix.
# Use the supported WoW64 prefix already prepared by the host build.
PREFIX="$HOME/wine-ps4-build/prefix-wow64"
test -s "$PREFIX/system.reg" || { echo "prepared WoW64 Wine prefix is missing" >&2; exit 92; }
WINEPREFIX="$PREFIX" WINEDEBUG=-all "$WINE/wine" cmd /c ver
WINEPREFIX="$PREFIX" "$WINE/wineserver" -w'''
if needle_prefix in s:
    s = s.replace(needle_prefix, replacement_prefix, 1)
elif 'prefix-win32' not in s:
    raise SystemExit('Mono prefix assignment not found; refusing patch')
if 'Preflight copied Mono prefix' not in s:
    if needle not in s:
        raise SystemExit('Expected Mono prefix copy block not found; refusing patch')
    s = s.replace(needle, replacement, 1)
msi_old = '    WINEPREFIX="$tmp" WINEDEBUG=-all DISPLAY= WAYLAND_DISPLAY= "$WINE/wine" msiexec /i "$msi" /qn'
msi_new = '''    # The MSI's REMOVEUSERINSTALLS custom action is an x86 helper that Wine
    # cannot start reliably under this WoW64 prefix. It only removes legacy
    # per-user Mono installs; this is a fresh isolated CI prefix, so suppress
    # that cleanup action while retaining the MSI's file/registry install.
    command -v msiinfo >/dev/null || { echo "msitools (msiinfo) is required" >&2; exit 92; }
    command -v msibuild >/dev/null || { echo "msitools (msibuild) is required" >&2; exit 92; }
    # Keep the patched MSI beside its external cabinet: Windows Installer resolves
    # the Media table's "winemono-support.cab" relative to the MSI's own directory.
    support_dir="$DIR/wine-mono-$MONO/support"
    msi_native="$support_dir/winemono-support.msi"
    cab_native="$support_dir/winemono-support.cab"
    test -s "$msi_native" || { echo "Wine Mono source MSI missing: $msi_native" >&2; exit 92; }
    test -s "$cab_native" || { echo "Wine Mono cabinet missing beside MSI: $cab_native" >&2; exit 92; }
    patched_msi="$support_dir/winemono-support-ci.msi"
    cp "$msi_native" "$patched_msi"
    seq_idt="$DIR/InstallExecuteSequence.idt"
    msiinfo export "$patched_msi" InstallExecuteSequence > "$seq_idt"
    python3 - "$seq_idt" <<'IDT'
import sys
from pathlib import Path
p = Path(sys.argv[1])
lines = p.read_text(encoding="utf-8").splitlines()
if len(lines) < 3:
    raise SystemExit("Invalid InstallExecuteSequence IDT export")
header = lines[:3]
rows = [line for line in lines[3:] if line.strip()]
matches = [line for line in rows if line.split("\\t", 1)[0] == "REMOVEUSERINSTALLS"]
if not matches:
    raise SystemExit("REMOVEUSERINSTALLS was not present in InstallExecuteSequence; refusing silent MSI modification")
rows = [line for line in rows if line.split("\\t", 1)[0] != "REMOVEUSERINSTALLS"]
p.write_text("\\n".join(header + rows) + "\\n", encoding="utf-8")
print("Suppressed only REMOVEUSERINSTALLS in the isolated CI MSI database")
IDT
    msibuild "$patched_msi" -i "$seq_idt"
    if msiinfo export "$patched_msi" InstallExecuteSequence | python3 -c 'import sys; rows=sys.stdin.read().splitlines()[3:]; sys.exit(0 if any(row.partition(chr(9))[0] == "REMOVEUSERINSTALLS" for row in rows) else 1)'; then
        echo "REMOVEUSERINSTALLS remains scheduled in patched MSI" >&2
        exit 92
    fi
    X86_MSI="$WINE/../lib/wine/i386-windows/msiexec.exe"
    test -s "$X86_MSI" || { echo "32-bit Wine msiexec missing: $X86_MSI" >&2; exit 92; }
    file "$X86_MSI" | grep -q 'PE32 executable' || { echo "installed i386 msiexec.exe is not PE32" >&2; exit 92; }
    echo "Install Wine Mono using patched MSI (cleanup custom action disabled)"
    if timeout --signal=TERM --kill-after=10s 180s env WINEARCH=wow64 WINEPREFIX="$tmp" WINEDEBUG=+loaddll "$WINE/wine" "$X86_MSI" /i "Z:$(echo "$patched_msi" | tr / '\\\\')" /qn >"$DIR/msiexec-install.log" 2>&1; then
        :
    else
        msi_status=$?
        tail -n 120 "$DIR/msiexec-install.log" || true
        WINEPREFIX="$tmp" "$WINE/wineserver" -k || true
        echo "Wine Mono MSI failed or timed out (status=$msi_status)" >&2
        exit 91
    fi
    WINEPREFIX="$tmp" "$WINE/wineserver" -w'''
if msi_old in s:
    s = s.replace(msi_old, msi_new, 1)
elif 'Preflight Wine Installer (msiexec)' not in s:
    raise SystemExit('Expected Wine Mono msiexec invocation not found; refusing patch')
p.write_text(s)
PY
bash "$WINEPS4/scripts/fetch-addons.sh"
# A checksum-valid archive is not enough: ensure all shared-install trees contain files.
for addon in "wine-mono-10.4.1" "wine-gecko-2.47.4-x86" "wine-gecko-2.47.4-x86_64"; do
  addon_dir="$HOME/wineps4-build/addons/$addon"
  test -d "$addon_dir" || fail "missing extracted add-on directory: $addon_dir"
  find "$addon_dir" -type f -print -quit | grep -q . || fail "empty extracted add-on directory: $addon_dir"
done
test -s "$HOME/wineps4-build/addons/wine-mono-10.4.1/support/winemono-support.msi" || fail "Wine Mono support MSI missing"
test -s "$HOME/wineps4-build/addons/wine-mono-10.4.1/support/winemono-support.cab" || fail "Wine Mono support CAB missing"
echo "== Generate WineGStreamer media registry delta =="
bash "$WINEPS4/scripts/make-media-reg.sh"
test -s "$WINEPS4/app/media/system.reg" || fail "media registry delta missing"

echo "== Build Win32, browser, HTTPS and Media Foundation tests =="
bash "$WINEPS4/tests/build.sh"
echo "== Build .NET Framework and XNA test executables =="
bash "$ROOT/scripts/build_dotnet_tests_ci.sh"
for f in hello.exe hello32.exe window.exe browser.exe https-test.exe https-test32.exe mediatest.exe mediatest32.exe; do
  test -s "$WINEPS4/tests/$f" || fail "missing Windows test $f"
done
test -s "$WINEPS4/tests/dotnet/README.txt" || fail "dotnet test README missing"

echo "== Compile WinePS4 and its lite image and launcher =="
bash "$WINEPS4/app/build.sh" all
test -s "$PSB/build/wineps4/wineps4_eboot/eboot.bin" || fail "main PS4 eboot missing"
test -s "$PSB/build/wineps4/wineps4lite_eboot/eboot.bin" || fail "lite PS4 eboot missing"
test -s "$PSB/build/wineps4-launcher/wineps4_launcher_eboot/eboot.bin" || fail "launcher eboot missing"

echo "== Stage and package WinePS4 v$VERSION =="
bash "$WINEPS4/app/package.sh"
PKG="$ROOT/out/WinePS4-v$VERSION.pkg"
test -s "$PKG" || fail "final PKG not found at $PKG"
MAGIC="$(od -An -tx1 -N4 "$PKG" | tr -d '[:space:]')"
[[ "$MAGIC" == "7f434e54" ]] || fail "invalid PS4 PKG magic: $MAGIC"
test "$(stat -c %s "$PKG")" -gt 100000000 || fail "PKG unexpectedly small"
SFO="$PSB/build/wineps4/stage/sce_sys/param.sfo"
test -s "$SFO" || fail "staged param.sfo missing"
strings "$SFO" | grep -Fxq "WINE00002" || fail "SFO title ID is not WINE00002"
strings "$SFO" | grep -Fxq "WinePS4" || fail "SFO title missing"
{
  echo "product=WinePS4"
  echo "version=$VERSION"
  echo "title_id=WINE00002"
  echo "pkg_magic=$MAGIC"
  echo "pkg_bytes=$(stat -c %s "$PKG")"
  echo "pkg_sha256=$(sha256sum "$PKG" | cut -d' ' -f1)"
  echo "main_eboot_sha256=$(sha256sum "$PSB/build/wineps4/wineps4_eboot/eboot.bin" | cut -d' ' -f1)"
  echo "lite_eboot_sha256=$(sha256sum "$PSB/build/wineps4/wineps4lite_eboot/eboot.bin" | cut -d' ' -f1)"
  echo "launcher_eboot_sha256=$(sha256sum "$PSB/build/wineps4-launcher/wineps4_launcher_eboot/eboot.bin" | cut -d' ' -f1)"
  echo "freetype=2.13.3"
  echo "ffmpeg=7.1.1"
  echo "mesa=26.0.8+ps4-kit+OpenCE+OrbisWeb"
  echo "OpenCE_patch_selection=commits-1,2,4; commit-3-equivalent-in-ps4-kit-0024+0025"
  echo "dxvk=3.1.1"
  echo "wine=11.0"
  echo "wine_source_branch=wine-11.0"
  echo "wine_patch_series_sha256=$(sha256sum "$WINEPS4/patches/wine-ps4.patch" | cut -d' ' -f1)"
  echo "ps4_kit_commit=$(git -C "$HOME/ps4-kit" rev-parse HEAD)"
  echo "OpenOrbis=v0.5.4"
} > "$ROOT/out/WinePS4-v$VERSION.manifest.txt"
sha256sum "$PKG" > "$ROOT/out/WinePS4-v$VERSION.pkg.sha256"
file "$PKG"
ls -lh "$PKG" "$ROOT/out/WinePS4-v$VERSION.manifest.txt" "$ROOT/out/WinePS4-v$VERSION.pkg.sha256"
echo "WinePS4 v$VERSION PKG built and header/SFO audited."
