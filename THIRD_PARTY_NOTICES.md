# Third-party source and licensing notices

This repository does not vendor copies of third-party source trees. WinePS4 is included as a Git submodule at the exact upstream commit recorded in the Git tree.

- **WinePS4 v01.31** — https://github.com/iHaiDeeZ/WinePS4 — upstream states LGPL-2.1-or-later. Its license and notices remain in the submodule; do not remove or overwrite them.
- **ps4-kit** — https://github.com/iHaiDeeZ/ps4-kit — upstream states MIT. It is a build prerequisite, not copied into this repository.
- **Wine** — https://gitlab.winehq.org/wine/wine — Wine's own licensing applies to the host build and its output.
- **DXVK** — https://github.com/doitsujin/dxvk — upstream licensing applies to release binaries used by the package.
- **Wine Mono / wine-gecko** — WineHQ distribution terms and notices apply to downloaded add-ons.

Only fetch and redistribute third-party binaries when their respective licenses permit it. Do not commit generated SDK/sysroot contents, Wine builds, add-ons, game executables, user-supplied Windows programs, credentials or PKG outputs.
