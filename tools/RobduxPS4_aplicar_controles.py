#!/usr/bin/env python3
"""Apply only the compiled PS4 controller runtime and its runtime markers over GoldHEN FTP.

Backs up every target locally and remotely, validates the public payload, verifies
TITLE_ID and the active client bundle, then writes only eboot.bin + controller/cache
markers. It never installs a PKG or changes param.sfo, client assets, or user data.
"""
import ftplib
import getpass
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path
import shutil
import sys
import urllib.request
import zipfile

PAYLOAD_URL = "https://github.com/ayoubnoob543-lab/Roblox-PS4/releases/download/robdux-inplace-rbdx00002-33/RobduxPS4-inplace-runtime-RBDX00002.zip"
PAYLOAD_SHA256 = "4b270d4380a1d1496671e39504d85b9aa84344c971680eb233e8f7932a703b5d"
TITLE_ID = "RBDX00002"
APP_DIR = "/user/app/RBDX00002"
BACKUP_ROOT = "/data/robdux/backups"
FILES = (
    "eboot.bin",
    "client-pad",
    "client-direct-pad",
    "client-disk-shader-cache",
    "client-session-shader-cache",
    "client-texture-cache-128",
)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read_remote(ftp, path):
    chunks = []
    ftp.retrbinary("RETR " + path, chunks.append)
    return b"".join(chunks)

def write_remote(ftp, path, data):
    ftp.storbinary("STOR " + path, io.BytesIO(data))
    if read_remote(ftp, path) != data:
        raise RuntimeError("Verificación FTP fallida: " + path)

def ensure_dir(ftp, path):
    current = ""
    for part in [p for p in path.split("/") if p]:
        current += "/" + part
        try:
            ftp.mkd(current)
        except ftplib.error_perm:
            old = ftp.pwd()
            try:
                ftp.cwd(current)
            except ftplib.all_errors as exc:
                raise RuntimeError("No puedo crear/acceder a " + current + ": " + str(exc))
            finally:
                ftp.cwd(old)

def parse_title_id(data):
    if len(data) < 20 or data[:4] != b"\x00PSF":
        raise RuntimeError("param.sfo inválido")
    key_off = int.from_bytes(data[8:12], "little")
    data_off = int.from_bytes(data[12:16], "little")
    count = int.from_bytes(data[16:20], "little")
    for i in range(count):
        off = 20 + i * 16
        if off + 16 > len(data):
            break
        kr = int.from_bytes(data[off:off+2], "little")
        length = int.from_bytes(data[off+4:off+8], "little")
        vr = int.from_bytes(data[off+12:off+16], "little")
        end = data.find(b"\0", key_off + kr)
        if end < 0:
            continue
        key = data[key_off+kr:end].decode("ascii", "ignore")
        if key == "TITLE_ID":
            return data[data_off+vr:data_off+vr+length].split(b"\0",1)[0].decode("ascii")
    raise RuntimeError("TITLE_ID no encontrado")

def load_payload(work):
    print("[1/7] Descargando payload de controles #33...")
    req = urllib.request.Request(PAYLOAD_URL, headers={"User-Agent":"RobduxPS4-Controls/1.0"})
    archive = work / "controls-payload.zip"
    with urllib.request.urlopen(req, timeout=120) as response, archive.open("wb") as out:
        shutil.copyfileobj(response, out)
    raw_zip = archive.read_bytes()
    if digest(raw_zip) != PAYLOAD_SHA256:
        raise RuntimeError("SHA-256 del ZIP no coincide; no se tocará la consola")
    with zipfile.ZipFile(io.BytesIO(raw_zip)) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError("ZIP dañado: " + bad)
        names = set(z.namelist())
        if not set(FILES + ("inplace-manifest.json",)).issubset(names):
            raise RuntimeError("El ZIP no contiene todos los archivos de controles")
        if any(n.startswith("/") or ".." in Path(n).parts for n in names):
            raise RuntimeError("Ruta insegura dentro del ZIP")
        manifest = json.loads(z.read("inplace-manifest.json"))
        if manifest.get("format") != "robdux-inplace-runtime-v1":
            raise RuntimeError("Formato de payload desconocido")
        if manifest.get("target_title_id") != TITLE_ID:
            raise RuntimeError("El payload no es para " + TITLE_ID)
        payload = {name:z.read(name) for name in FILES}
    for name, data in payload.items():
        info = manifest.get("files", {}).get(name)
        if not info or len(data) != info.get("bytes") or digest(data) != info.get("sha256"):
            raise RuntimeError("Hash/tamaño incorrecto: " + name)
    return payload, manifest

def main():
    host = input("IP PS4 [192.168.1.7]: ").strip() or "192.168.1.7"
    port_text = input("Puerto FTP GoldHEN [2121]: ").strip() or "2121"
    user = input("Usuario FTP [anonymous]: ").strip() or "anonymous"
    password = "" if user == "anonymous" else getpass.getpass("Contraseña FTP: ")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = Path.home() / "Downloads" / "RobduxPS4-controls-backup" / stamp
    backup.mkdir(parents=True, exist_ok=True)

    payload, manifest = load_payload(backup)
    print("[2/7] Conectando por FTP...")
    ftp = ftplib.FTP()
    ftp.connect(host, int(port_text), timeout=25)
    ftp.login(user, password)
    ftp.set_pasv(True)

    sfo = read_remote(ftp, APP_DIR + "/sce_sys/param.sfo")
    installed = parse_title_id(sfo)
    if installed != TITLE_ID:
        raise RuntimeError("La app instalada es " + installed + ", no " + TITLE_ID)
    selector = read_remote(ftp, "/data/robdux-active-client").decode("utf-8","replace").strip()
    if not selector or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-" for c in selector):
        raise RuntimeError("Selector de cliente inválido")
    client_root = "/data/robdux/clients/" + selector
    old = ftp.pwd()
    try:
        ftp.cwd(client_root)
    finally:
        ftp.cwd(old)
    print("[3/7] App y cliente comprobados:", installed, "/", selector)

    originals = {}
    absent = set()
    for name in FILES:
        path = APP_DIR + "/" + name
        try:
            originals[name] = read_remote(ftp, path)
        except ftplib.error_perm:
            absent.add(name)
    originals["param.sfo"] = sfo
    for name, data in originals.items():
        (backup / name.replace("/", "_") + Path(".bak")).write_bytes(data)
    (backup / "backup-manifest.json").write_text(json.dumps({
        "title_id":installed, "client":selector, "created":stamp,
        "files":{k:{"bytes":len(v),"sha256":digest(v)} for k,v in originals.items()},
        "previously_absent":sorted(absent),
        "payload_source_commit":manifest.get("source_commit"),
        "payload_eboot_sha256":manifest.get("eboot_sha256")
    },indent=2),encoding="utf-8")
    print("[4/7] Copias locales creadas:", backup)

    remote_backup = BACKUP_ROOT + "/controls-" + stamp
    ensure_dir(ftp, remote_backup)
    for name, data in originals.items():
        write_remote(ftp, remote_backup + "/" + name.replace("/", "_"), data)
    print("[5/7] Copia remota verificada:", remote_backup)

    print("\nSe aplicarán SOLO estos archivos:")
    for name in FILES:
        print(" -", name, len(payload[name]), "bytes")
    print("No se tocarán param.sfo, assets, bundle del cliente ni datos.")
    print("IMPORTANTE: el arranque físico de esta build aún no está verificado.")
    answer = input('\nCierra la app en PS4 y escribe APLICAR CONTROLES para continuar: ').strip()
    if answer != "APLICAR CONTROLES":
        print("Cancelado. La instalación sigue intacta.")
        ftp.quit()
        return 2

    written = []
    try:
        print("[6/7] Aplicando y verificando...")
        for name in FILES:
            path = APP_DIR + "/" + name
            write_remote(ftp, path, payload[name])
            written.append(name)
        for name in FILES:
            if digest(read_remote(ftp, APP_DIR + "/" + name)) != digest(payload[name]):
                raise RuntimeError("Comprobación final fallida: " + name)
    except Exception as exc:
        print("ERROR; restaurando archivos originales...")
        for name in reversed(written):
            path = APP_DIR + "/" + name
            try:
                if name in absent:
                    ftp.delete(path)
                else:
                    write_remote(ftp, path, originals[name])
            except Exception as rollback_error:
                print("RESTAURACIÓN MANUAL NECESARIA:", name, rollback_error)
        raise RuntimeError("Aplicación fallida; backups en " + str(backup) + " y " + remote_backup + ". " + str(exc))

    print("[7/7] CONTROLES APLICADOS Y SHA-256 VERIFICADO.")
    print("Backup PC:", backup)
    print("Backup PS4:", remote_backup)
    print("Mapa: stick izq=WASD; Cross=salto; Square=interactuar; Triangle=acción;")
    print("Circle/OPTIONS=atrás; L1=F; R1=R; L2=Ctrl; R2=Alt; L3=correr;")
    print("D-pad=puntero; touchpad click=click; R3 conserva el modo cursor.")
    print("Share/PS y gestos táctiles no están mapeados por la API disponible.")
    print("No se ha instalado PKG. Reinicia la app para probar. Arranque físico no garantizado.")
    ftp.quit()
    return 0

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
