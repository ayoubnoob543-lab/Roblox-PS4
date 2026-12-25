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
# Patch the pinned add-on fetcher: keep MSI Registry-table writes, suppress
# only the five helper custom actions, and recreate framework fake DLLs from
# the host prefix using the release's own dotnetfakedlls.inf.
python3 "$ROOT/scripts/patch_wine_mono_ci.py" "$WINEPS4/scripts/fetch-addons.sh"
bash -n "$WINEPS4/scripts/fetch-addons.sh"
bash "$WINEPS4/scripts/fetch-addons.sh"
MONO_SUPPORT="$HOME/wineps4-build/addons/mono-support-10.4.1"
test -s "$MONO_SUPPORT/system.reg" || fail "Wine Mono MSI registry delta missing"
MONO_KEYS="$(grep -c '^\[' "$MONO_SUPPORT/system.reg")"
[[ "$MONO_KEYS" -ge 80 ]] || fail "Wine Mono registry delta incomplete: only $MONO_KEYS keys"
# Validate only the 14 fake-DLL filenames declared by each INF section.
# A recursive file count is invalid here: Framework contains other Mono/.NET
# support files and may contain nested directories unrelated to fake DLLs.
MONO_COUNTS="$(python3 - "$HOME/wineps4-build/addons/wine-mono-10.4.1/support/dotnetfakedlls.inf" "$MONO_SUPPORT/drive_c/windows" <<'WINEPS4_AUDIT_MONO_INF'
import sys
from pathlib import Path

inf, root = Path(sys.argv[1]), Path(sys.argv[2])
sections = {}
current = None
for raw in inf.read_text(encoding="utf-8").splitlines():
    line = raw.split(";", 1)[0].strip()
    if not line:
        continue
    if line.startswith("[") and line.endswith("]"):
        current = line[1:-1].strip()
        sections[current] = []
    elif current:
        sections[current].append(line)

def expected(section, arch):
    name = next((line.split("=", 1)[1].strip() for line in sections.get(section, [])
                 if line.lower().startswith("winefakedlls=")), None)
    if not name or name not in sections:
        raise SystemExit(f"{inf}: missing WineFakeDlls section for {section}")
    paths = []
    for row in sections[name]:
        fields = [part.strip() for part in row.split(",")]
        if len(fields) != 3 or fields[0] != "10" or not fields[2]:
            raise SystemExit(f"{inf}: malformed fake-DLL row: {row}")
        rel = Path(fields[1].replace("\\", "/"))
        if rel.is_absolute() or ".." in rel.parts or not rel.parts or rel.parts[0].lower() != "microsoft.net":
            raise SystemExit(f"{inf}: unsafe destination: {fields[1]}")
        if arch == "x64":
            rel = Path(*[("Framework64" if p.lower() == "framework" else p) for p in rel.parts])
        paths.append(root / rel / fields[2])
    if len(paths) != 14:
        raise SystemExit(f"{section}: expected 14 INF entries, found {len(paths)}")
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        raise SystemExit(f"{section}: {len(missing)} INF-listed files missing: " + ", ".join(missing))
    return paths

x86 = expected("DefaultInstall", "x86")
x64 = expected("DefaultInstall.ntamd64", "x64")
if set(x86) & set(x64):
    raise SystemExit("x86 and x64 INF destinations overlap in final Mono support tree")
print(f"{len(x86)} {len(x64)}")
WINEPS4_AUDIT_MONO_INF
)"
read -r MONO_FAKE32 MONO_FAKE64 <<< "$MONO_COUNTS"
[[ "$MONO_FAKE32" -eq 14 ]] || fail "Wine Mono x86 Framework fake DLLs incomplete: $MONO_FAKE32/14"
[[ "$MONO_FAKE64" -eq 14 ]] || fail "Wine Mono x64 Framework fake DLLs incomplete: $MONO_FAKE64/14"
echo "Wine Mono support verified: $MONO_KEYS registry keys, $MONO_FAKE32 x86 and $MONO_FAKE64 x64 INF-listed fake DLLs"
# A checksum-valid archive is not enough: ensure all shared-install trees contain files.
for addon in "wine-mono-10.4.1" "wine-gecko-2.47.4-x86" "wine-gecko-2.47.4-x86_64"; do
  addon_dir="$HOME/wineps4-build/addons/$addon"
  test -d "$addon_dir" || fail "missing extracted add-on directory: $addon_dir"
  find "$addon_dir" -type f -print -quit | grep -q . || fail "empty extracted add-on directory: $addon_dir"
done
test -s "$HOME/wineps4-build/addons/wine-mono-10.4.1/support/winemono-support.msi" || fail "Wine Mono support MSI missing"
test -s "$HOME/wineps4-build/addons/wine-mono-10.4.1/support/winemono-support.cab" || fail "Wine Mono support CAB missing"
echo "== Prepare both Wine regsvr32 builtins for media registration =="
# wineboot did not materialize regsvr32.exe in this cached WoW64 prefix.
# Seed each architecture from the exact installed host-Wine builtin tree.
for spec in "x86_64-windows:system32" "i386-windows:syswow64"; do
  arch="${spec%%:*}"
  win_dir="${spec##*:}"
  source_exe="$HOME/wine-ps4-build/install/wine-wow64/lib/wine/$arch/regsvr32.exe"
  target_exe="$WINEPREFIX/drive_c/windows/$win_dir/regsvr32.exe"
  test -s "$source_exe" || fail "host Wine $arch regsvr32.exe missing: $source_exe"
  mkdir -p "$(dirname "$target_exe")"
  install -m 0644 "$source_exe" "$target_exe"
  test -s "$target_exe" || fail "failed to stage $arch regsvr32.exe"
  file "$target_exe"
done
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
