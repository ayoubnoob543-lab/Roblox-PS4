# WinePS4 v01.31 build

This is a public build/CI workspace. It pins upstream WinePS4 as a Git submodule; generated binaries, SDKs and local build trees stay out of Git.

## Pinned upstream inputs

- WinePS4: https://github.com/iHaiDeeZ/WinePS4
- Release: v01.31
- Commit: `31372f9397eb0207627c88df238af9351d358bd5`
- Submodule path: `vendor/WinePS4`
- ps4-kit revision used by upstream v01.31: `d01df4b0c847c3a004299f5f52cc0f721ec29d56`

Initialize and verify:

```bash
git submodule update --init --recursive
make check
```

## Upstream build graph

The upstream build is not one CMake invocation. It requires:

1. Wine 11.0 patched with `vendor/WinePS4/patches/wine-ps4.patch`.
2. A host Linux Wine WoW64 build and prepared Wine prefix.
3. ps4-kit at its compatible revision, OpenOrbis/PacBrew toolchain, prepared PS4 sysroot and libc++.
4. PS4-side FreeType and FFmpeg builds.
5. PS4 Mesa/RADV/Zink static libraries, including the WinePS4-specific Mesa worktree changes.
6. DXVK 3.1.1, Wine Mono 10.4.1, wine-gecko 2.47.4 and generated media registry assets.
7. WinePS4 test executables, then upstream `app/build.sh all` and `app/package.sh`.

The authoritative version-specific instructions are upstream's `docs/BUILDING.md` at the pinned submodule commit. Do not silently substitute newer dependencies or unpinned branches.

## Build stages

### Stage A — source integrity (automatic)

The PR/push workflow checks the submodule gitlink and checked-out commit, required upstream files and shell syntax.

### Stage B — host Wine prerequisite (manual)

Open Actions → Host Wine 11 prerequisite → Run workflow and set `build_host_wine=true`. This compiles host-side Wine WoW64 and its prefix, then uploads a short-lived artifact. It does not build the PS4 runtime or PKG.

### Stage C — full PS4 runtime and PKG (not yet automated)

The full package target is:

```bash
make wineps4-runtime
```

It deliberately checks for the complete prerequisite tree and fails early if anything is missing. A clean GitHub-hosted Ubuntu runner does not contain ps4-kit, its large seeded sysroot, PS4-side dependency outputs or the WinePS4-specific Mesa worktree. The upstream ps4-kit seed script expects an existing sysroot by default; the previous staged workflow therefore could not produce a PKG from a clean runner.

Do not mark Stage C complete until CI provisions these inputs from reproducible, pinned sources, completes all upstream build steps, audits the resulting PKG and uploads it. Do not use a cached opaque sysroot as an unexplained substitute for a reproducible build.

## Output and limitations

A successful full build should produce `dist/WinePS4-v01.31.pkg`. This is the upstream WinePS4 application PKG, not a Roblox4 package and not proof that Roblox works. Roblox Windows client compatibility with Wine/Hyperion remains unproven; this project does not bypass anti-cheat, authentication, licensing or platform security.

Physical PS4 installation and execution must be tested separately. CI success is not a console test.
