#!/usr/bin/env python3
# Robdux PS4 performance audit. Read-only: deliberately does not alter Vulkan
# synchronization or enable experimental frame overlap.
from __future__ import annotations
import argparse, datetime, hashlib, os, re, sys
from pathlib import Path

CANDIDATES = [
    Path.cwd(),
    Path.home() / "Downloads" / "RobduxPS4-source" / "RobduxPs4-main",
    Path.home() / "Downloads" / "RobduxPs4-main",
]
FRAME = Path("ports/orbis/graphics/ps4gl/ps4gl-frame.c")
HEADER = Path("ports/orbis/graphics/ps4gl/ps4gl-frame.h")
PROFILE = Path("ports/orbis/graphics/ps4gl/ps4gl-profile.h")

def locate(explicit):
    roots = [Path(explicit).expanduser()] if explicit else CANDIDATES
    for root in roots:
        if (root / FRAME).is_file() and (root / HEADER).is_file():
            return root.resolve()
    raise FileNotFoundError("No encuentro Robdux. Usa --root ""C:\\ruta\\RobduxPs4-main"".")

def read(root, rel):
    p = root / rel
    return p.read_text(encoding="utf-8", errors="replace") if p.is_file() else ""

def hits(text, pattern):
    return [(i, line.strip()) for i, line in enumerate(text.splitlines(), 1)
            if re.search(pattern, line)]

def main():
    ap = argparse.ArgumentParser(description="Auditoría de rendimiento Robdux PS4 (sin modificar fuentes).")
    ap.add_argument("--root", help="Carpeta raíz de RobduxPs4-main; autodetección si se omite.")
    args = ap.parse_args()
    try:
        root = locate(args.root)
    except Exception as e:
        print("ERROR:", e); return 2

    frame, header, profile = read(root, FRAME), read(root, HEADER), read(root, PROFILE)
    files = [FRAME, HEADER, PROFILE]
    report = []
    def add(s=""): report.append(s)

    add("ROBDUX PS4 — PERFORMANCE AUDIT")
    add("Fecha UTC: " + datetime.datetime.now(datetime.timezone.utc).isoformat())
    add("Raíz: " + str(root))
    add("")
    add("1) SINCRONIZACIÓN DE FRAMES")
    for pattern, label in [
        (r"vkWaitForFences", "Espera CPU por fence Vulkan"),
        (r"vkQueueSubmit", "Envío de comandos GPU"),
        (r"vkQueuePresentKHR", "Presentación"),
        (r"vkAcquireNextImageKHR", "Adquisición de imagen"),
        (r"allow_overlap", "Modo experimental de solapamiento"),
        (r"ps4glFrameSubmitPending", "API de submit pendiente"),
    ]:
        found = hits(frame + "\n" + header, pattern)
        add(f"{label}: {len(found)} coincidencia(s)")
        for line, text in found[:8]: add(f"  L{line}: {text}")

    add("")
    add("2) DIAGNÓSTICO AUTOMÁTICO")
    sync_wait = "vkWaitForFences" in frame and "ps4glFramePresent" in frame
    guarded = "if(f->state==3)FRAME_TRY(ps4glFrameWait" in frame
    overlap_guard = "allow_overlap" in header and "scheduler must own queue/image ordering" in header
    if sync_wait:
        add("CUELLO DE BOTELLA POSIBLE: el camino normal espera la fence antes de presentar.")
        add("Esto serializa CPU/GPU; medir PS4GL_TIME_WAIT y PS4GL_TIME_PRESENT para cuantificarlo.")
    if overlap_guard:
        add("SOLAPAMIENTO: está marcado como experimental y exige ordenación externa de cola/imagen.")
        add("NO activar allow_overlap sin validar scheduler, pins de recursos y tests de regresión.")
    if guarded:
        add("La ruta de presentación espera una submission pendiente; quitar esa espera a ciegas no es seguro.")
    if "PS4GL_TIME_WAIT" in profile and "PS4GL_TIME_QUEUE_SUBMIT" in profile:
        add("Hay contadores temporales para WAIT y QUEUE_SUBMIT en el perfilador.")
    add("")
    add("3) LIMITACIONES")
    add("- Este script no puede medir FPS reales: necesita una sesión de juego en la PS4.")
    add("- No cambia fences, VSync, resolución, swapchain, cachés ni el código de controles.")
    add("- No activa el solapamiento experimental: podría reutilizar recursos mientras la GPU los usa.")
    add("")
    add("4) SIGUIENTE PRUEBA EN PS4")
    add("- Reproduce la misma escena durante 60–120 s y conserva el log completo.")
    add("- Busca las líneas HPL frame y cualquier salida de perfil PS4GL.")
    add("- Compara WAIT/PRESENT frente a DRAW/PACK/UNIFORMS; no sumes fases anidadas.")
    add("- Si WAIT domina, el arreglo real requiere scheduler multi-frame y recursos por frame, no solo quitar vkWaitForFences.")
    add("")
    add("5) HASHES DE FUENTE")
    for rel in files:
        p = root / rel
        if p.is_file():
            digest = hashlib.sha256(p.read_bytes()).hexdigest()
            add(f"{rel}: SHA256 {digest}")
        else:
            add(f"{rel}: NO EXISTE")

    out = root / "RobduxPS4-performance-audit.txt"
    out.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print("\nInforme guardado:", out)
    print("Fuentes intactas: no se ha aplicado ningún parche.")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
