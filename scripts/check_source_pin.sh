#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
EXPECTED="31372f9397eb0207627c88df238af9351d358bd5"
SUBMODULE="$ROOT/vendor/WinePS4"
command -v git >/dev/null || { echo "git is required" >&2; exit 2; }
test -f "$ROOT/.gitmodules" || { echo ".gitmodules is missing" >&2; exit 2; }
grep -Fq 'path = vendor/WinePS4' "$ROOT/.gitmodules"
grep -Fq 'url = https://github.com/iHaiDeeZ/WinePS4.git' "$ROOT/.gitmodules"
actual_tree="$(git -C "$ROOT" ls-tree HEAD vendor/WinePS4 | awk '{print $3}')"
test "$actual_tree" = "$EXPECTED" || { echo "Git tree pin mismatch: expected $EXPECTED, got ${actual_tree:-<missing>}" >&2; exit 1; }
test -d "$SUBMODULE/.git" || test -f "$SUBMODULE/.git" || { echo "Submodule not checked out; initialize recursive submodules" >&2; exit 1; }
actual_worktree="$(git -C "$SUBMODULE" rev-parse HEAD)"
test "$actual_worktree" = "$EXPECTED" || { echo "Submodule mismatch: expected $EXPECTED, got $actual_worktree" >&2; exit 1; }
for file in app/build.sh app/package.sh docs/BUILDING.md; do test -s "$SUBMODULE/$file" || { echo "Missing upstream file: $file" >&2; exit 1; }; done
bash -n "$SUBMODULE/app/build.sh" "$SUBMODULE/app/package.sh"
echo "WinePS4 v01.31 source pin verified: $EXPECTED"
