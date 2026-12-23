#!/usr/bin/env bash
# CI equivalent of WinePS4/tests/dotnet/build.sh using Mono's C# compiler on Linux.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TESTS="$ROOT/vendor/WinePS4/tests/dotnet"
MONO="$HOME/wineps4-build/addons/wine-mono-10.4.1"
command -v mcs >/dev/null || { echo "mcs missing (install mono-devel)" >&2; exit 2; }
test -d "$MONO/lib/mono/gac/WineMono.FNA" || { echo "WineMono.FNA missing in $MONO" >&2; exit 2; }
cd "$TESTS"
mkdir -p obj
FNA_DLL="$(find "$MONO/lib/mono/gac/WineMono.FNA" -mindepth 2 -maxdepth 2 -name WineMono.FNA.dll -print -quit)"
test -s "$FNA_DLL"
cp "$FNA_DLL" obj/WineMono.FNA.dll
CSC=(mcs -nologo -optimize+)
COMMON=(-r:System.Core -r:System.Xml)
GUI=(-r:System.Windows.Forms -r:System.Drawing -r:System.Core)

"${CSC[@]}" -unsafe -platform:anycpu -target:exe -out:dotnet-console.exe "${COMMON[@]}" Console.cs TestLog.cs
"${CSC[@]}" -unsafe -platform:x86 -target:exe -out:dotnet-console32.exe "${COMMON[@]}" Console.cs TestLog.cs
"${CSC[@]}" -platform:anycpu -target:winexe -out:dotnet-winforms.exe "${GUI[@]}" WinForms.cs TestLog.cs
"${CSC[@]}" -platform:anycpu -target:winexe -out:dotnet-webbrowser.exe "${GUI[@]}" WebBrowser.cs TestLog.cs
"${CSC[@]}" -platform:x86 -target:winexe -out:dotnet-webbrowser32.exe "${GUI[@]}" WebBrowser.cs TestLog.cs
"${CSC[@]}" -platform:x86 -target:winexe -out:xna.exe -r:obj/WineMono.FNA.dll "${COMMON[@]}" Xna.cs TestLog.cs
"${CSC[@]}" -platform:anycpu -target:winexe -out:xna64.exe -r:obj/WineMono.FNA.dll "${COMMON[@]}" Xna.cs TestLog.cs
for driver in d3d11 vulkan opengl; do cp xna.exe "xna-$driver.exe"; done
rm -rf obj
for exe in *.exe; do test -s "$exe"; done
sha256sum *.exe
ls -lh *.exe
