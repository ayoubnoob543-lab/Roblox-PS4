#!/usr/bin/env python3
# Robdux PS4 safe updater - Python standard library only.
# Downloads and verifies the in-place payload, audits the installed app,
# creates local and remote backups, then requires explicit consent to replace eboot.bin.
# Marker files are integrity-checked but are NOT deployed by this version.
import argparse
import ftplib
import getpass
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import urllib.request
import zipfile
from datetime import datetime

RELEASE_ZIP = "https://github.com/ayoubnoob543-lab/Roblox-PS4/releases/download/robdux-inplace-rbdx00002-31/RobduxPS4-inplace-runtime-RBDX00002.zip"
TARGET_ID = "RBDX00002"
APP_DIR = "/user/app/RBDX00002"
REMOTE_BACKUP_ROOT = "/data/robdux/backups"
REQUIRED = ("eboot.bin", "client-pad", "client-direct-pad",
            "client-disk-shader-cache", "client-session-shader-cache",
            "client-texture-cache-128")
MARKERS = REQUIRED[1:]

def sha256(data):
    return hashlib.sha256(data).hexdigest()

def ftp_cwd(ftp, path):
    old = ftp.pwd()
    try:
        ftp.cwd(path)
        return True
    except ftplib.all_errors:
        return False
    finally:
        try:
            ftp.cwd(old)
        except ftplib.all_errors:
            pass

def ftp_read(ftp, path):
    chunks = []
    ftp.retrbinary("RETR " + path, chunks.append)
    return b"".join(chunks)

def ftp_write(ftp, path, data):
    import io
    ftp.storbinary("STOR " + path, io.BytesIO(data))

def parse_sfo_title_id(data):
    if len(data) < 20 or data[:4] != b"\x00PSF":
        raise RuntimeError("param.sfo ausente o inválido")
    key_off = int.from_bytes(data[8:12], "little")
    data_off = int.from_bytes(data[12:16], "little")
    count = int.from_bytes(data[16:20], "little")
    for i in range(count):
        off = 20 + i * 16
        if off + 16 > len(data):
            break
        key_rel = int.from_bytes(data[off:off+2], "little")
        length = int.from_bytes(data[off+4:off+8], "little")
        value_rel = int.from_bytes(data[off+12:off+16], "little")
        end = data.find(b"\0", key_off + key_rel)
        if end < 0:
            continue
        key = data[key_off + key_rel:end].decode("ascii", "ignore")
        if key == "TITLE_ID":
            raw = data[data_off + value_rel:data_off + value_rel + length]
            return raw.split(b"\0", 1)[0].decode("ascii", "strict")
    raise RuntimeError("TITLE_ID no encontrado en param.sfo")

def main():
    ap = argparse.ArgumentParser(description="Audita y actualiza Robdux por FTP GoldHEN; no instala PKG.")
    ap.add_argument("--host", default="192.168.1.7")
    ap.add_argument("--port", type=int, default=2121)
    ap.add_argument("--user", default="anonymous")
    ap.add_argument("--password", default=None)
    ap.add_argument("--out", default=str(Path.home() / "Downloads" / "RobduxPS4-backups"))
    ap.add_argument("--apply-unverified-eboot", action="store_true",
                    help="Permite sustituir eboot.bin aunque el arranque físico de esta build no está verificado.")
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    work = Path(args.out).expanduser().resolve() / stamp
    work.mkdir(parents=True, exist_ok=True)
    zip_path = work / "payload.zip"
    extract = work / "payload"
    extract.mkdir()

    print("[1/6] Descargando payload público #31...")
    req = urllib.request.Request(RELEASE_ZIP, headers={"User-Agent": "RobduxPS4-Updater/1.1"})
    with urllib.request.urlopen(req, timeout=90) as response, zip_path.open("wb") as out:
        shutil.copyfileobj(response, out)
    with zipfile.ZipFile(zip_path) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError("ZIP corrupto: " + bad)
        z.extractall(extract)

    manifest_path = extract / "inplace-manifest.json"
    if not manifest_path.is_file():
        raise RuntimeError("No existe inplace-manifest.json")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("format") != "robdux-inplace-runtime-v1":
        raise RuntimeError("Formato de payload desconocido")
    if manifest.get("target_title_id") != TARGET_ID:
        raise RuntimeError("TITLE_ID objetivo inesperado")
    for name in REQUIRED:
        p = extract / name
        info = manifest.get("files", {}).get(name)
        if not p.is_file() or not info:
            raise RuntimeError("Falta archivo/registro: " + name)
        raw = p.read_bytes()
        if len(raw) != info.get("bytes") or sha256(raw) != info.get("sha256"):
            raise RuntimeError("SHA/tamaño incorrecto: " + name)
    print("      ZIP y SHA-256 verificados.")
    print("      Nota: los 5 marcadores se verifican, pero esta versión solo despliega eboot.bin.")

    password = args.password if args.password is not None else (
        "" if args.user == "anonymous" else getpass.getpass("Contraseña FTP: "))
    ftp = ftplib.FTP()
    ftp.connect(args.host, args.port, timeout=20)
    ftp.login(args.user, password)
    ftp.set_pasv(True)
    print("[2/6] Comprobando instalación...")
    if not ftp_cwd(ftp, APP_DIR):
        raise RuntimeError("No puedo acceder a " + APP_DIR + "; no se ha escrito nada.")
    sfo = ftp_read(ftp, APP_DIR + "/sce_sys/param.sfo")
    installed_id = parse_sfo_title_id(sfo)
    if installed_id != TARGET_ID:
        raise RuntimeError("La app instalada es " + installed_id + ", esperaba " + TARGET_ID)
    existing_eboot = ftp_read(ftp, APP_DIR + "/eboot.bin")
    selector = ftp_read(ftp, "/data/robdux-active-client").decode("utf-8", "replace").strip()
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", selector):
        raise RuntimeError("Selector de cliente inválido; abortando.")
    client_root = "/data/robdux/clients/" + selector
    if not ftp_cwd(ftp, client_root):
        raise RuntimeError("No se encuentra el bundle cliente actual: " + client_root)
    print("      TITLE_ID correcto; cliente actual:", selector)

    print("[3/6] Creando copia local...")
    (work / "original-eboot.bin").write_bytes(existing_eboot)
    (work / "original-param.sfo").write_bytes(sfo)
    (work / "backup-manifest.json").write_text(json.dumps({
        "title_id": installed_id, "app_dir": APP_DIR, "client": selector,
        "eboot_sha256": sha256(existing_eboot), "created": stamp
    }, indent=2), encoding="utf-8")

    print("[4/6] Preparando copia remota...")
    remote_dir = REMOTE_BACKUP_ROOT + "/" + stamp
    try:
        ftp.cwd("/data/robdux")
        try:
            ftp.mkd("backups")
        except ftplib.error_perm:
            pass
        ftp.cwd(REMOTE_BACKUP_ROOT)
        ftp.mkd(stamp)
        ftp.cwd(remote_dir)
        ftp_write(ftp, "eboot.bin", existing_eboot)
        ftp_write(ftp, "param.sfo", sfo)
        if ftp_read(ftp, "eboot.bin") != existing_eboot:
            raise RuntimeError("Verificación de copia remota fallida")
    except ftplib.all_errors as e:
        raise RuntimeError("No pude verificar la copia remota; no se modifica la app: " + str(e))
    print("      Copia remota verificada:", remote_dir)

    if not args.apply_unverified_eboot:
        print("[5/6] PREVIA COMPLETADA. No se ha modificado la app.")
        print("      Esta build no tiene arranque físico verificado.")
        print("      Para autorizar el reemplazo del eboot, vuelve a ejecutar con:")
        print("      --apply-unverified-eboot")
        print("      Backup local:", work)
        print("      Backup PS4:", remote_dir)
        ftp.quit()
        return 2

    print("[5/6] ADVERTENCIA: el eboot nuevo no tiene arranque físico verificado.")
    answer = input("Escribe ACTUALIZAR para sustituir eboot.bin: ").strip()
    if answer != "ACTUALIZAR":
        print("Cancelado; app intacta.")
        ftp.quit()
        return 2

    new_eboot = (extract / "eboot.bin").read_bytes()
    try:
        ftp_write(ftp, APP_DIR + "/eboot.bin", new_eboot)
        if sha256(ftp_read(ftp, APP_DIR + "/eboot.bin")) != sha256(new_eboot):
            raise RuntimeError("La verificación del eboot nuevo ha fallado")
    except Exception:
        print("ERROR al aplicar. Restaurando eboot original...")
        ftp_write(ftp, APP_DIR + "/eboot.bin", existing_eboot)
        if ftp_read(ftp, APP_DIR + "/eboot.bin") != existing_eboot:
            raise RuntimeError("FALLO CRÍTICO: restauración no verificada; backup en " + remote_dir)
        raise
    print("[6/6] eboot sustituido y SHA-256 verificado.")
    print("No se ha instalado ningún PKG ni se han tocado param.sfo/client assets.")
    print("Backup local:", work)
    print("Backup PS4:", remote_dir)
    ftp.quit()
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        print("No continúes si no se ha confirmado el backup.", file=sys.stderr)
        sys.exit(1)
