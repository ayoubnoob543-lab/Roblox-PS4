#!/usr/bin/env python3
"""Download the newest native-gamepad runtime and apply it to the existing PS4 app over FTP.

No PKG installation. Only eboot.bin and runtime marker files are replaced.
The script verifies the installed Title ID, client bundle, payload hashes, local and
remote backups, every FTP write, and rolls back on any deployment error.
"""
import ftplib
import getpass
import hashlib
import io
import json
from datetime import datetime
from pathlib import Path
import re
import shutil
import sys
import urllib.request
import zipfile

OWNER_REPO = "ayoubnoob543-lab/Roblox-PS4"
TAG_PREFIX = "robdux-inplace-rbdx00002-"
MIN_NATIVE_RUN = 37  # Reject legacy #33 and interim builds before the native bridge.
ASSET_NAME = "RobduxPS4-inplace-runtime-RBDX00002.zip"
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

def sha(data):
    return hashlib.sha256(data).hexdigest()

def request(url, timeout=120):
    req = urllib.request.Request(url, headers={
        "User-Agent": "RobduxPS4-NativeGamepad-Updater/2.0",
        "Accept": "application/vnd.github+json",
    })
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return response.read()

def decode_release_list(raw):
    """Accept a normal GitHub JSON array and concatenated JSON arrays from proxies."""
    decoder = json.JSONDecoder()
    text = raw.decode("utf-8-sig").strip()
    documents = []
    pos = 0
    while pos < len(text):
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if pos >= len(text):
            break
        value, end = decoder.raw_decode(text, pos)
        documents.append(value)
        pos = end
    releases = []
    for value in documents:
        if isinstance(value, list):
            releases.extend(value)
        elif isinstance(value, dict) and value.get("tag_name"):
            releases.append(value)
        elif isinstance(value, dict) and value.get("message"):
            raise RuntimeError("GitHub API: " + str(value["message"]))
        else:
            raise RuntimeError("Respuesta inesperada de GitHub al listar releases.")
    if not releases:
        raise RuntimeError("GitHub no devolvió ningún release.")
    return releases

def newest_release():
    url = f"https://api.github.com/repos/{OWNER_REPO}/releases?per_page=100"
    try:
        releases = decode_release_list(request(url, 45))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise RuntimeError("Respuesta JSON de GitHub inválida: " + str(exc))
    candidates = []
    for r in releases:
        tag = str(r.get("tag_name", ""))
        suffix = tag[len(TAG_PREFIX):] if tag.startswith(TAG_PREFIX) else ""
        if suffix.isdigit() and int(suffix) >= MIN_NATIVE_RUN and not r.get("draft", False):
            candidates.append(r)
    if not candidates:
        raise RuntimeError("No hay ningún release del nuevo runtime nativo. Espera a que termine el Action.")
    candidates.sort(key=lambda r: r.get("published_at") or r.get("created_at") or "", reverse=True)
    release = candidates[0]
    asset = next((a for a in release.get("assets", []) if a.get("name") == ASSET_NAME), None)
    if not asset:
        raise RuntimeError("El release más reciente no contiene el ZIP de despliegue.")
    return release, asset

def read_remote(ftp, path):
    chunks = []
    ftp.retrbinary("RETR " + path, chunks.append)
    return b"".join(chunks)

def write_remote(ftp, path, data):
    ftp.storbinary("STOR " + path, io.BytesIO(data))
    actual = read_remote(ftp, path)
    if sha(actual) != sha(data):
        raise RuntimeError("Verificación FTP fallida: " + path)

def ensure_dir(ftp, path):
    current = ""
    for part in [x for x in path.split("/") if x]:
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
            return data[data_off+vr:data_off+vr+length].split(b"\0", 1)[0].decode("ascii")
    raise RuntimeError("TITLE_ID no encontrado en param.sfo")

def load_payload(work):
    print("[1/8] Buscando el último runtime compilado...")
    release, asset = newest_release()
    print("      Release:", release["tag_name"])
    raw = request(asset["browser_download_url"], 180)
    archive = work / ASSET_NAME
    archive.write_bytes(raw)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        bad = z.testzip()
        if bad:
            raise RuntimeError("ZIP dañado: " + bad)
        names = set(z.namelist())
        required = set(FILES) | {"inplace-manifest.json"}
        if not required.issubset(names):
            raise RuntimeError("El ZIP no contiene todos los archivos: " + repr(sorted(required-names)))
        if any(n.startswith("/") or ".." in Path(n).parts for n in names):
            raise RuntimeError("Ruta insegura dentro del ZIP")
        manifest = json.loads(z.read("inplace-manifest.json"))
        if manifest.get("format") != "robdux-inplace-runtime-v1":
            raise RuntimeError("Formato de payload desconocido")
        if manifest.get("target_title_id") != TITLE_ID:
            raise RuntimeError("El payload no es para " + TITLE_ID)
        if manifest.get("physical_boot_verified") is not False:
            print("      Nota: el manifiesto no marca arranque físico como verificado.")
        payload = {name: z.read(name) for name in FILES}
    for name, data in payload.items():
        info = manifest.get("files", {}).get(name)
        if not info or len(data) != info.get("bytes") or sha(data) != info.get("sha256"):
            raise RuntimeError("Hash/tamaño incorrecto: " + name)
    return payload, manifest, release["tag_name"]

def main():
    host = input("IP PS4 [192.168.1.7]: ").strip() or "192.168.1.7"
    port = int(input("Puerto FTP GoldHEN [2121]: ").strip() or "2121")
    user = input("Usuario FTP [anonymous]: ").strip() or "anonymous"
    password = "" if user == "anonymous" else getpass.getpass("Contraseña FTP: ")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = Path.home() / "Downloads" / "RobduxPS4-native-gamepad-backup" / stamp
    backup.mkdir(parents=True, exist_ok=True)
    payload, manifest, tag = load_payload(backup)

    ftp = ftplib.FTP()
    try:
        print("[2/8] Conectando a la PS4...")
        ftp.connect(host, port, timeout=30)
        ftp.login(user, password)
        ftp.set_pasv(True)
        sfo = read_remote(ftp, APP_DIR + "/sce_sys/param.sfo")
        installed = parse_title_id(sfo)
        if installed != TITLE_ID:
            raise RuntimeError("La app instalada es " + installed + ", no " + TITLE_ID)
        selector = read_remote(ftp, "/data/robdux-active-client").decode("utf-8", "replace").strip()
        if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", selector):
            raise RuntimeError("Selector de cliente inválido")
        client_root = "/data/robdux/clients/" + selector
        old = ftp.pwd()
        try:
            ftp.cwd(client_root)
        finally:
            ftp.cwd(old)
        print("[3/8] App y cliente comprobados:", installed, "/", selector)

        originals = {}
        absent = set()
        for name in FILES:
            try:
                originals[name] = read_remote(ftp, APP_DIR + "/" + name)
            except ftplib.error_perm:
                absent.add(name)
        originals["param.sfo"] = sfo
        for name, data in originals.items():
            (backup / (name.replace("/", "_") + ".bak")).write_bytes(data)
        (backup / "backup-manifest.json").write_text(json.dumps({
            "title_id": installed, "client": selector, "release": tag, "created": stamp,
            "files": {k: {"bytes": len(v), "sha256": sha(v)} for k, v in originals.items()},
            "previously_absent": sorted(absent),
            "new_eboot_sha256": manifest["eboot_sha256"],
        }, indent=2), encoding="utf-8")
        print("[4/8] Copias locales creadas:", backup)

        remote_backup = BACKUP_ROOT + "/native-gamepad-" + stamp
        ensure_dir(ftp, remote_backup)
        for name, data in originals.items():
            write_remote(ftp, remote_backup + "/" + name.replace("/", "_"), data)
        print("[5/8] Copia remota verificada:", remote_backup)

        print("\nSe reemplazarán SOLO estos archivos:")
        for name in FILES:
            print(" -", name, f"({len(payload[name]):,} bytes)")
        print("No se tocarán app.pkg, param.sfo, assets, bundles ni datos de usuario.")
        print("El Action valida la compilación, pero el arranque físico debe probarse en tu PS4.")
        answer = input('\nCierra la app en PS4 y escribe APLICAR GAMEPAD para continuar: ').strip()
        if answer != "APLICAR GAMEPAD":
            print("Cancelado. La instalación sigue intacta.")
            return 2

        written = []
        try:
            print("[6/8] Aplicando archivos...")
            for name in FILES:
                write_remote(ftp, APP_DIR + "/" + name, payload[name])
                written.append(name)
            print("[7/8] Verificando todos los archivos en la consola...")
            for name in FILES:
                if sha(read_remote(ftp, APP_DIR + "/" + name)) != sha(payload[name]):
                    raise RuntimeError("Comprobación final fallida: " + name)
        except Exception as exc:
            print("ERROR; restaurando el estado anterior...")
            for name in reversed(written):
                path = APP_DIR + "/" + name
                try:
                    if name in absent:
                        ftp.delete(path)
                    else:
                        write_remote(ftp, path, originals[name])
                except Exception as rollback_error:
                    print("RESTAURACIÓN MANUAL NECESARIA:", name, rollback_error)
            raise RuntimeError("Aplicación fallida; backups: " + str(backup) + " / " + remote_backup + ". " + str(exc))

        print("[8/8] GAMEPAD NATIVO APLICADO Y SHA-256 VERIFICADO.")
        print("Release:", tag)
        print("Backup PC:", backup)
        print("Backup PS4:", remote_backup)
        print("Mando: botones PS4 + D-pad + sticks analógicos + gatillos; conexión/desconexión.")
        print("No se ha instalado PKG. Cierra y vuelve a abrir la app para probar.")
        return 0
    finally:
        try:
            ftp.quit()
        except Exception:
            pass

if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print("ERROR:", exc, file=sys.stderr)
        sys.exit(1)
