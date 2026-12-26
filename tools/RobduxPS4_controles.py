#!/usr/bin/env python3
"""Robdux PS4 input repair helper.

Finds the RobduxPs4 checkout, verifies the exact upstream input implementation,
backs up every file before changing it, fixes the confirmed Cross->jump mismatch,
and writes an audit report for controls whose Orbis event path is not implemented.
It deliberately does not invent OPTIONS/touchpad bitmasks or claim native support.
"""
from pathlib import Path
from datetime import datetime
import hashlib, re, shutil, sys

PAD = Path("ports/orbis/runtime/pad_pointer.h")
PROBE = Path("ports/orbis/linker/client_probe.cpp")
INPUT_DOC = Path("ports/orbis/INPUT.md")
OLD = "const bool pressed[]={y<80,x<80,y>176,x>176,(buttons&(0x8000|0x100000))!=0,"
NEW = "const bool pressed[]={y<80,x<80,y>176,x>176,(buttons&(0x4000|0x100000))!=0,"

def locate():
    home = Path.home()
    candidates = [Path.cwd(), home/"Downloads/RobduxPS4-source/RobduxPs4-main",
                  home/"Downloads/RobduxPs4-main", home/"source/RobduxPs4"]
    for start in candidates:
        for root in (start, *start.parents):
            if (root/".git").exists() and (root/PAD).is_file():
                return root.resolve()
    for base in (home/"Downloads", home/"Documents"):
        if base.exists():
            try:
                for f in base.glob("**/ports/orbis/runtime/pad_pointer.h"):
                    root = f.parents[3]
                    if (root/".git").exists():
                        return root.resolve()
            except (OSError, PermissionError):
                pass
    return None

def backup(path, folder):
    folder.mkdir(parents=True, exist_ok=True)
    target = folder/(path.name + "." + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".bak")
    shutil.copy2(path, target)
    return target

def main():
    root = locate()
    if not root:
        print("ERROR: no encuentro el checkout RobduxPs4.")
        print("Descomprime/clona RobduxPs4 y ejecuta este .py desde cualquier carpeta.")
        return 2

    pad = root/PAD
    probe = root/PROBE
    if not probe.is_file():
        print("ERROR: falta client_probe.cpp; checkout incompleto o versión distinta.")
        return 3

    raw = pad.read_bytes()
    try:
        source = raw.decode("utf-8")
        probe_text = probe.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        print("ERROR: fuente no UTF-8; no se modificó nada.")
        return 4

    report = []
    report.append("Robdux PS4 controller audit")
    report.append("Repository: " + str(root))
    report.append("pad_pointer.h SHA256 before: " + hashlib.sha256(raw).hexdigest())
    report.append("")
    report.append("CONFIRMED SOURCE BEHAVIOUR:")
    report.append("- GameplayPad sends evdev keyboard events through NativeGLInterface_nativePassKeyEvent.")
    report.append("- Existing key table: W/A/S/D, Space, E, LeftShift.")
    report.append("- Existing gameplay jump mask was Square (0x8000) plus an additional bit.")
    report.append("- PS4 Cross is 0x4000; patch below moves jump to Cross while retaining the extra bit.")
    report.append("- UI adapter: Cross=click, Circle=Back, left stick/D-pad=pointer.")
    report.append("- Pad input is opt-in via /app0/client-pad; direct gameplay path additionally needs /app0/client-direct-pad.")
    report.append("")
    report.append("NOT IMPLEMENTED / NOT SAFE TO GUESS:")
    report.append("- OPTIONS, SHARE, touchpad contact/click, L1/R1/L2/R2 and the remaining face/shoulder actions.")
    report.append("- INPUT.md explicitly describes menu pointer emulation, not complete native Roblox gamepad support.")
    report.append("- This helper does not fabricate Orbis button constants or pretend those controls work.")

    changed = False
    if NEW in source:
        report.append("")
        report.append("PATCH: Cross->jump already present; no source edit needed.")
    elif OLD in source:
        backup_path = backup(pad, root/"RobduxPS4-backups")
        patched = source.replace(OLD, NEW, 1)
        if patched.count(NEW) != 1:
            shutil.copy2(backup_path, pad)
            print("ERROR: post-patch validation failed; restored backup.")
            return 5
        pad.write_text(patched, encoding="utf-8", newline="")
        if NEW not in pad.read_text(encoding="utf-8"):
            shutil.copy2(backup_path, pad)
            print("ERROR: read-back validation failed; restored backup.")
            return 6
        changed = True
        report.append("")
        report.append("PATCH: applied Cross(0x4000)->jump; backup: " + str(backup_path))
    else:
        report.append("")
        report.append("PATCH: source signature differs; no code was modified.")
        report.append("Current SHA256: " + hashlib.sha256(raw).hexdigest())
        report.append("Manual source review is required for this upstream revision.")

    # Capture relevant source anchors for a reproducible report.
    for label, text in (("GameplayPad", source), ("client_probe", probe_text)):
        matches = [line.strip() for line in text.splitlines()
                   if any(term in line for term in ("GameplayPad", "send_pad_key", "direct_pad",
                       "client-pad", "client-direct-pad", "dpad=pointer", "scePadReadState"))]
        report.append("")
        report.append(label + " anchors:")
        report.extend(matches[:30] or ["(no matching anchors)"])

    report_path = root/"RobduxPS4-control-audit.txt"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("OK - auditoría terminada")
    print("Repo:", root)
    print("Parche Cross->salto:", "APLICADO" if changed else "YA ESTABA / SIN CAMBIOS")
    print("Informe:", report_path)
    print("Backup:", root/"RobduxPS4-backups" if changed else "no necesario")
    print("")
    print("IMPORTANTE: OPTIONS/touchpad y el resto de botones no están implementados en la ruta actual.")
    print("Para tenerlos de verdad hace falta modificar el runtime C++ y recompilar/instalar un PKG.")
    print("Este .py no toca README ni looper.cpp/idle_backoff.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
