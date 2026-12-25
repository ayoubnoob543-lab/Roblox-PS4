#!/usr/bin/env python3
"""Create Wine Mono's prefix support registry without executing its MSI custom actions.

The shared Wine Mono runtime is still shipped in share/wine/mono. This file
contains the support-package registry entries documented by Playport decision
0077, adapted to WinePS4's versioned add_registry_keys marker.
"""
from pathlib import Path
import sys

VERSION = "10.4.1"
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "wineps4-build/addons" / f"mono-support-{VERSION}" / "system.reg"

# Registry values observed from Wine Mono's support MSI after installation.
# Keep the single 64-bit hive view: WinePS4's WoW64 prefix intentionally does
# not seed Software\\Wow6432Node (which would shadow unrelated HKLM keys).
KEYS = {
    r"Software\Microsoft\.NETFramework": [
        ("InstallRoot", "sz", r"C:\windows\Microsoft.NET\Framework64" + "\\"),
    ],
    r"Software\Microsoft\.NETFramework\policy\v1.0": [],
    r"Software\Microsoft\.NETFramework\policy\v1.1": [],
    r"Software\Microsoft\.NETFramework\policy\v2.0": [
        ("50727", "sz", "50727-50727"),
    ],
    r"Software\Microsoft\.NETFramework\policy\v3.0": [],
    r"Software\Microsoft\.NETFramework\policy\v4.0": [
        ("30319", "sz", "30319-30319"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v1.1.4322": [
        ("Install", "dword", 1), ("SP", "dword", 1),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v2.0.50727": [
        ("Install", "dword", 1), ("OCM", "dword", 1), ("SP", "dword", 2),
        ("Version", "sz", "2.2.50727.5420"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v3.0": [
        ("Install", "dword", 1), ("SP", "dword", 2),
        ("Version", "sz", "3.0.30729.5420"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v3.0\Setup": [
        ("InstallSuccess", "dword", 1), ("Version", "sz", "3.0.30729.5420"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v3.5": [
        ("Install", "dword", 1), ("SP", "dword", 1),
        ("Version", "sz", "3.5.30729.4926"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v3.5\1033": [
        ("Install", "dword", 1),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v4\Client": [
        ("Install", "dword", 1), ("Release", "dword", 0x82348),
        ("Servicing", "dword", 0), ("TargetVersion", "sz", "4.0.0"),
        ("Version", "sz", "4.7.03190"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v4\Full": [
        ("Install", "dword", 1), ("Release", "dword", 0x82348),
        ("Servicing", "dword", 0), ("TargetVersion", "sz", "4.0.0"),
        ("Version", "sz", "4.7.03190"),
    ],
    r"Software\Microsoft\NET Framework Setup\NDP\v4\Full\1033": [
        ("Install", "dword", 1), ("Release", "dword", 0x82348),
        ("Servicing", "dword", 0),
    ],
    r"Software\Microsoft\Active Setup\Installed Components\{7131646D-CD3C-40F4-97B9-CD9E4E6262EF}": [
        ("", "sz", ".NET Framework"), ("ComponentID", "sz", ".NETFramework"),
        ("Locale", "sz", ""), ("Version", "sz", "2,0,50727,0"),
    ],
    r"Software\Microsoft\Active Setup\Installed Components\{CB2F7EDD-9D1F-43C1-90FC-4F52EAE172A1}": [
        ("", "sz", ".NET Framework"), ("ComponentID", "sz", ".NETFramework"),
        ("Locale", "sz", ""), ("Version", "sz", "1,0,4322,1"),
    ],
    r"Software\Microsoft\XNA\Framework\v4.0": [
        ("Installed", "dword", 1), ("ProductVersion", "sz", "4.0.20823.0"),
    ],
    r"Software\Classes\CLSID\{0ae2deb0-f901-478b-bb9f-881ee8066788}\InProcServer32": [
        ("", "sz", "mscoree.dll"), ("ThreadingModel", "sz", "Both"),
    ],
    r"Software\Classes\CLSID\{0ae2deb0-f901-478b-bb9f-881ee8066788}\InProcServer32\4.0.30319": [
        ("ImplementedInThisVersion", "sz", ""),
    ],
    r"Software\Classes\CLSID\{0ae2deb0-f901-478b-bb9f-881ee8066788}\InProcServer32\ProgID": [
        ("", "sz", "CorSymWriter_SxS"),
    ],
    r"Software\Classes\CLSID\{0ae2deb0-f901-478b-bb9f-881ee8066788}\InProcServer32\Server": [
        ("", "sz", "diasymreader.dll"),
    ],
    r"Software\Classes\CorSymWriter_SxS": [
        ("", "sz", "NDP SymWriter"),
    ],
    r"Software\Classes\CorSymWriter_SxS\CLSID": [
        ("", "sz", "{0ae2deb0-f901-478b-bb9f-881ee8066788}"),
    ],
}

def reg_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")

def render_value(name: str, kind: str, value) -> str:
    lhs = "@" if not name else f'"{reg_escape(name)}"'
    if kind == "dword":
        return f"{lhs}=dword:{value:08x}"
    return f'{lhs}="{reg_escape(value)}"'

def main() -> None:
    if VERSION != "10.4.1":
        raise SystemExit("Wine Mono version changed: review registry values before updating")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        "WINE REGISTRY Version 2",
        ";; All keys relative to REGISTRY\\Machine",
        "",
        "#arch=win64",
        "",
        ";; Wine Mono support keys; MSI custom actions intentionally not executed.",
        "",
        r"[Software\\Wine\\WinePS4\\MonoSupport\\10.4.1] 1",
        '"Version"="10.4.1"',
        "",
    ]
    for key in sorted(KEYS, key=str.lower):
        lines.append("[" + key.replace("\\", "\\\\") + "]")
        lines.extend(render_value(*entry) for entry in KEYS[key])
        lines.append("")
    text = "\n".join(lines)
    required = [
        r"[Software\\Microsoft\\NET Framework Setup\\NDP\\v4\\Full]",
        r"[Software\\Microsoft\\XNA\\Framework\\v4.0]",
        r"[Software\\Classes\\CLSID\\{0ae2deb0-f901-478b-bb9f-881ee8066788}\\InProcServer32]",
    ]
    if any(item not in text for item in required):
        raise SystemExit("generated registry is missing a required .NET/XNA/COM key")
    if text.count("\n[") != len(KEYS) + 1:
        raise SystemExit("unexpected registry section count or missing unique marker")
    OUT.write_text(text, encoding="utf-8")
    print(f"Generated {OUT}: {len(KEYS) + 1} registry sections; no MSI custom action was run")

if __name__ == "__main__":
    main()
