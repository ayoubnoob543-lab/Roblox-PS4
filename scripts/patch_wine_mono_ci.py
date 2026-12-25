#!/usr/bin/env python3
"""Patch WinePS4's pinned Wine Mono add-on fetcher for the WoW64 CI host.

The Wine Mono MSI remains the source of truth for its 89 registry entries.
Only its helper custom actions are removed from InstallExecuteSequence. The
fake Framework DLLs from dotnetfakedlls.inf are recreated from the matching
builtin DLLs in the prepared host prefix.
"""
from pathlib import Path
import sys

MSI_LINE = '    WINEPREFIX="$tmp" WINEDEBUG=-all DISPLAY= WAYLAND_DISPLAY= "$WINE/wine" msiexec /i "$msi" /qn'
FOLLOWING = '    WINEPREFIX="$tmp" "$WINE/wineserver" -w\n    mkdir -p "$SUP/drive_c"'

REPLACEMENT = r'''    # Install the MSI's standard Registry table, but do not launch its five
    # helper custom actions (the x86 installinf helper fails in this WoW64 host).
    command -v msiinfo >/dev/null || { echo "msitools (msiinfo) is required" >&2; exit 92; }
    command -v msibuild >/dev/null || { echo "msitools (msibuild) is required" >&2; exit 92; }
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
suppressed = {"REMOVEUSERINSTALLS", "INSTALLFAKEDLLS", "INSTALLFAKEDLLS64", "UNREGISTERDLLS", "UNREGISTERDLLS64"}
matches = [line for line in rows if line.split("\t", 1)[0] in suppressed]
if len(matches) != len(suppressed):
    missing = sorted(suppressed - {line.split("\t", 1)[0] for line in matches})
    raise SystemExit("Expected Wine Mono helper actions missing from MSI sequence: " + ", ".join(missing))
rows = [line for line in rows if line.split("\t", 1)[0] not in suppressed]
p.write_text("\n".join(header + rows) + "\n", encoding="utf-8")
print("Suppressed five Wine Mono helper custom actions; MSI registry actions remain enabled")
IDT
    msibuild "$patched_msi" -i "$seq_idt"
    if msiinfo export "$patched_msi" InstallExecuteSequence | python3 -c 'import sys; rows=sys.stdin.read().splitlines()[3:]; bad={"REMOVEUSERINSTALLS","INSTALLFAKEDLLS","INSTALLFAKEDLLS64","UNREGISTERDLLS","UNREGISTERDLLS64"}; sys.exit(0 if any(row.partition(chr(9))[0] in bad for row in rows) else 1)'; then
        echo "Wine Mono helper custom actions remain scheduled in patched MSI" >&2
        exit 92
    fi
    X86_MSI="$WINE/../lib/wine/i386-windows/msiexec.exe"
    test -s "$X86_MSI" || { echo "32-bit Wine msiexec missing: $X86_MSI" >&2; exit 92; }
    file "$X86_MSI" | grep -q 'PE32 executable' || { echo "installed i386 msiexec.exe is not PE32" >&2; exit 92; }
    echo "Install Wine Mono support MSI with standard registry actions only"
    if timeout --signal=TERM --kill-after=10s 180s env WINEARCH=wow64 WINEPREFIX="$tmp" WINEDEBUG=+loaddll "$WINE/wine" "$X86_MSI" /i "Z:$(echo "$patched_msi" | tr / '\\')" /qn >"$DIR/msiexec-install.log" 2>&1; then
        :
    else
        msi_status=$?
        tail -n 120 "$DIR/msiexec-install.log" || true
        WINEPREFIX="$tmp" "$WINE/wineserver" -k || true
        echo "Wine Mono MSI failed or timed out (status=$msi_status)" >&2
        exit 91
    fi
    WINEPREFIX="$tmp" "$WINE/wineserver" -w
    # Recreate the two INF sections without launching installinf-x86.exe.
    python3 - "$DIR/wine-mono-$MONO/support/dotnetfakedlls.inf" "$PREFIX/drive_c/windows" "$tmp/drive_c/windows" "$WINE/../lib/wine" <<'WINEPS4_MANUAL_DOTNET_FAKEDLLS'
import shutil
import sys
from pathlib import Path

inf, source_root, target_root, builtin_root = map(Path, sys.argv[1:])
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

def collect_section(install_name, source_arch):
    selected = None
    for line in sections.get(install_name, []):
        if line.lower().startswith("winefakedlls="):
            selected = line.split("=", 1)[1].strip()
            break
    if not selected or selected not in sections:
        raise SystemExit(f"{inf}: {install_name} has no WineFakeDlls section")
    rows = []
    for raw in sections[selected]:
        fields = [part.strip() for part in raw.split(",")]
        if len(fields) != 3 or fields[0] != "10" or not fields[2] or Path(fields[2]).name != fields[2]:
            raise SystemExit(f"{inf}: unsupported fake-DLL row: {raw}")
        original_rel = Path(fields[1].replace("\\", "/"))
        if original_rel.is_absolute() or ".." in original_rel.parts or not original_rel.parts or original_rel.parts[0].lower() != "microsoft.net":
            raise SystemExit(f"{inf}: unsafe destination: {fields[1]}")
        target_rel = original_rel
        # Some Wine Mono INF versions reuse Framework paths for the amd64
        # section. Keep those 64-bit fake DLLs in Framework64, not Framework.
        if source_arch == "system32":
            target_rel = Path(*[("Framework64" if part.lower() == "framework" else part) for part in target_rel.parts])
        rows.append((raw, fields[2], original_rel, target_rel))
    if len(rows) != 14:
        raise SystemExit(f"{inf}: expected 14 fake DLLs for {install_name}, got {len(rows)}")
    return rows

x86_rows = collect_section("DefaultInstall", "syswow64")
x64_rows = collect_section("DefaultInstall.ntamd64", "system32")

# The MSI File table can lay down fake DLLs before our INF recreation. Remove
# only the exact INF-listed destinations for both architectures first; this
# prevents stale amd64 copies remaining in Framework beside the x86 copies.
for source_arch, rows in (("syswow64", x86_rows), ("system32", x64_rows)):
    for raw, filename, original_rel, target_rel in rows:
        stale = target_root / original_rel / filename
        if stale.is_file():
            stale.unlink()

def install_rows(install_name, source_arch, rows):
    builtin_arch = "i386-windows" if source_arch == "syswow64" else "x86_64-windows"
    for raw, filename, original_rel, target_rel in rows:
        src = source_root / source_arch / filename
        if not src.is_file():
            # Wine 11 deliberately excludes .NET fake executables from the
            # prefix's FakeDlls population. Their actual builtins remain in
            # the installed Wine PE directories; source them there instead.
            fallback = builtin_root / builtin_arch / filename
            if fallback.is_file():
                src = fallback
                print(f"{filename}: using installed Wine builtin {src}")
            else:
                raise SystemExit(
                    f"Wine builtin for {raw} is missing from prefix ({source_root / source_arch / filename}) "
                    f"and installed Wine ({fallback})"
                )
        dst = target_root / target_rel / filename
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    print(f"{install_name}: recreated {len(rows)} framework fake DLLs from {source_arch}")

install_rows("DefaultInstall", "syswow64", x86_rows)
install_rows("DefaultInstall.ntamd64", "system32", x64_rows)

x86_targets = [target_root / rel / name for _, name, _, rel in x86_rows]
x64_targets = [target_root / rel / name for _, name, _, rel in x64_rows]
if len(set(x86_targets) & set(x64_targets)):
    raise SystemExit(f"{inf}: x86 and x64 fake-DLL destinations overlap")
if not all(path.is_file() for path in x86_targets + x64_targets):
    raise SystemExit(f"{inf}: one or more recreated fake-DLL destinations are missing")
print("Wine Mono fake-DLL layout verified: 14 x86 Framework + 14 x64 Framework64")
WINEPS4_MANUAL_DOTNET_FAKEDLLS
    mkdir -p "$SUP/drive_c"'''

def patch(source: str) -> str:
    if "WINEPS4_MANUAL_DOTNET_FAKEDLLS" in source:
        return source
    old = MSI_LINE + "\n" + FOLLOWING
    if old not in source:
        raise SystemExit("expected Wine Mono MSI invocation block not found; refusing patch")
    return source.replace(old, REPLACEMENT, 1)

def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_wine_mono_ci.py <WinePS4/scripts/fetch-addons.sh>")
    path = Path(sys.argv[1])
    original = path.read_text(encoding="utf-8")
    updated = patch(original)
    if updated != original:
        path.write_text(updated, encoding="utf-8")
        print(f"Patched {path}: MSI registry retained; fake DLLs recreated from INF")
    else:
        print(f"{path}: Wine Mono CI patch already present")

if __name__ == "__main__":
    main()
