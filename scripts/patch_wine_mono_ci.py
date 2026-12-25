#!/usr/bin/env python3
"""Patch WinePS4's pinned Wine Mono add-on fetcher for MSI-free custom actions.

The MSI still performs its standard Registry-table writes. Only helper custom
actions are removed from InstallExecuteSequence; the fake Framework DLLs named
by the release's dotnetfakedlls.inf are copied from Wine's own WoW64 prefix.
"""
from pathlib import Path
import sys

SUPPRESS = {
    "REMOVEUSERINSTALLS",
    "INSTALLFAKEDLLS",
    "INSTALLFAKEDLLS64",
    "UNREGISTERDLLS",
    "UNREGISTERDLLS64",
}

def patch(source: str) -> str:
    if "WINEPS4_MANUAL_DOTNET_FAKEDLLS" in source:
        return source

    old_matches = 'matches = [line for line in rows if line.split("\\t", 1)[0] == "REMOVEUSERINSTALLS"]'
    new_matches = (
        'suppressed = {"REMOVEUSERINSTALLS", "INSTALLFAKEDLLS", "INSTALLFAKEDLLS64", "UNREGISTERDLLS", "UNREGISTERDLLS64"}\n'
        'matches = [line for line in rows if line.split("\\t", 1)[0] in suppressed]'
    )
    if old_matches not in source:
        raise SystemExit("expected REMOVEUSERINSTALLS IDT filter not found; refusing patch")
    source = source.replace(old_matches, new_matches, 1)

    old_filter = 'rows = [line for line in rows if line.split("\\t", 1)[0] != "REMOVEUSERINSTALLS"]'
    new_filter = 'rows = [line for line in rows if line.split("\\t", 1)[0] not in suppressed]'
    if old_filter not in source:
        raise SystemExit("expected MSI action removal filter not found; refusing patch")
    source = source.replace(old_filter, new_filter, 1)

    old_print = 'print("Suppressed only REMOVEUSERINSTALLS in the isolated CI MSI database")'
    new_print = 'print("Suppressed Wine Mono helper custom actions; standard MSI registry actions remain enabled")'
    if old_print not in source:
        raise SystemExit("expected MSI patch confirmation not found; refusing patch")
    source = source.replace(old_print, new_print, 1)

    old_verify = 'rows=sys.stdin.read().splitlines()[3:]; sys.exit(0 if any(row.partition(chr(9))[0] == "REMOVEUSERINSTALLS" for row in rows) else 1)'
    new_verify = 'rows=sys.stdin.read().splitlines()[3:]; bad={"REMOVEUSERINSTALLS","INSTALLFAKEDLLS","INSTALLFAKEDLLS64","UNREGISTERDLLS","UNREGISTERDLLS64"}; sys.exit(0 if any(row.partition(chr(9))[0] in bad for row in rows) else 1)'
    if old_verify not in source:
        raise SystemExit("expected patched MSI verification not found; refusing patch")
    source = source.replace(old_verify, new_verify, 1)

    old_block = '''    WINEPREFIX="$tmp" "$WINE/wineserver" -w
    mkdir -p "$SUP/drive_c"'''
    new_block = r'''    WINEPREFIX="$tmp" "$WINE/wineserver" -w
    # INSTALLFAKEDLLS is intentionally skipped because its x86 helper cannot
    # start in this WoW64 prefix. Recreate its documented INF file operations
    # from the matching builtin DLLs in the already-booted host Wine prefix.
    python3 - "$DIR/wine-mono-$MONO/support/dotnetfakedlls.inf" "$PREFIX/drive_c/windows" "$tmp/drive_c/windows" <<'WINEPS4_MANUAL_DOTNET_FAKEDLLS'
import shutil
import sys
from pathlib import Path

inf, source_root, target_root = map(Path, sys.argv[1:])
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

def install_section(install_name, source_arch):
    selected = None
    for line in sections.get(install_name, []):
        if line.lower().startswith("winefakedlls="):
            selected = line.split("=", 1)[1].strip()
            break
    if not selected or selected not in sections:
        raise SystemExit(f"{inf}: {install_name} has no WineFakeDlls section")
    copied = 0
    for raw in sections[selected]:
        fields = [part.strip() for part in raw.split(",")]
        if len(fields) < 3 or fields[0] != "10":
            raise SystemExit(f"{inf}: unsupported fake-DLL row: {raw}")
        rel = Path(fields[1].replace("\\", "/"))
        name = fields[2]
        if rel.is_absolute() or ".." in rel.parts or not rel.parts or rel.parts[0].lower() != "microsoft.net":
            raise SystemExit(f"{inf}: unsafe destination: {fields[1]}")
        src = source_root / source_arch / name
        dst = target_root / rel / name
        if not src.is_file():
            raise SystemExit(f"Wine builtin for {raw} is missing: {src}")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        copied += 1
    if copied < 10:
        raise SystemExit(f"{inf}: unexpectedly few fake DLLs for {install_name}: {copied}")
    print(f"{install_name}: copied {copied} framework fake DLLs from {source_arch}")

install_section("DefaultInstall", "syswow64")
install_section("DefaultInstall.ntamd64", "system32")
WINEPS4_MANUAL_DOTNET_FAKEDLLS
    mkdir -p "$SUP/drive_c"'''
    if old_block not in source:
        raise SystemExit("expected post-MSI support copy block not found; refusing patch")
    source = source.replace(old_block, new_block, 1)
    return source

def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: patch_wine_mono_ci.py <WinePS4/scripts/fetch-addons.sh>")
    path = Path(sys.argv[1])
    original = path.read_text(encoding="utf-8")
    updated = patch(original)
    if updated != original:
        path.write_text(updated, encoding="utf-8")
        print(f"Patched {path}: MSI registry writes retained; five helper custom actions bypassed")
    else:
        print(f"{path}: Wine Mono CI patch already present")

if __name__ == "__main__":
    main()
