#!/usr/bin/env python3
"""Robdux PS4 controller hotfix. Safe, signature-checked source patch."""
from pathlib import Path
from datetime import datetime
import hashlib, shutil, sys

REL = Path("ports/orbis/runtime/pad_pointer.h")
OLD = "const bool pressed[]={y<80,x<80,y>176,x>176,(buttons&(0x8000|0x100000))!=0,"
NEW = "const bool pressed[]={y<80,x<80,y>176,x>176,(buttons&(0x4000|0x100000))!=0,"

def locate():
    h=Path.home()
    starts=[Path.cwd(), h/"Downloads/RobduxPS4-source/RobduxPs4-main",
            h/"Downloads/RobduxPs4-main", h/"source/RobduxPs4"]
    for s in starts:
        for p in (s,*s.parents):
            if (p/".git").exists() and (p/REL).is_file():
                return p.resolve()
    for base in (h/"Downloads",h/"Documents"):
        if base.exists():
            try:
                for f in base.glob("**/ports/orbis/runtime/pad_pointer.h"):
                    root=f.parents[3]
                    if (root/".git").exists(): return root.resolve()
            except (OSError,PermissionError): pass
    return None

def main():
    root=locate()
    if not root:
        print("No encuentro RobduxPs4. Ejecuta este .py desde la carpeta del repo.")
        return 2
    f=root/REL
    original=f.read_bytes()
    try: source=original.decode("utf-8")
    except UnicodeDecodeError:
        print("Archivo no UTF-8; sin cambios."); return 3
    if NEW in source:
        print("Cross ya está configurado como salto."); return 0
    if OLD not in source:
        print("La firma del código no coincide con esta versión; no toqué nada.")
        print("SHA256:",hashlib.sha256(original).hexdigest()); return 4
    backup_dir=root/"RobduxPS4-backups"
    backup_dir.mkdir(exist_ok=True)
    backup=backup_dir/f"pad_pointer.h.{datetime.now():%Y%m%d-%H%M%S}.bak"
    shutil.copy2(f,backup)
    changed=source.replace(OLD,NEW,1)
    if changed==source or changed.count(NEW)!=1:
        print("Validación fallida; restaurando."); shutil.copy2(backup,f); return 5
    f.write_text(changed,encoding="utf-8",newline="")
    if NEW not in f.read_text(encoding="utf-8"):
        shutil.copy2(backup,f); print("Verificación fallida; restaurado."); return 6
    print("PARCHE APLICADO")
    print("Repo:",root)
    print("Archivo:",f)
    print("Backup:",backup)
    print("Cross (X) ahora activa salto; antes el salto estaba asignado a Square (□).")
    print("Circle (○) sigue siendo Back; stick izquierdo/D-pad siguen controlando el puntero.")
    print("No se inventan asignaciones para OPTIONS, SHARE/touchpad ni botones sin ruta comprobada.")
    print("El gamepad nativo completo no está implementado en este checkout.")
    print("Necesitas compilar e instalar un PKG nuevo; esto solo modifica el código fuente.")
    print("No modifica README ni looper.cpp/idle_backoff.")
    return 0

if __name__=="__main__": raise SystemExit(main())
