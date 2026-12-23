# CI status and acceptance gates

| Stage | Automation | Acceptance evidence | State |
|---|---|---|---|
| Source pin and shell checks | PR and main push | Exact gitlink + submodule commit; shell syntax | Implemented |
| Host Wine 11 WoW64 | Manual workflow dispatch | Host Wine install and prefix artifact | Link fix prepared; rerun pending |
| OpenOrbis/PacBrew and ps4-kit sysroot | Not automated | Reproducible pinned toolchain and sysroot | Missing |
| FreeType, FFmpeg and Mesa/RADV/Zink | Not automated | Target-library build logs and artifacts | Missing |
| DXVK/add-ons/media registry/test programs | Upstream preparation scripts | Checksummed inputs and generated assets | Missing |
| WinePS4 executable and PKG | `make wineps4-runtime` after prerequisites | Non-empty PKG, metadata audit and SHA-256 | Not built |
| Physical PS4 test | Manual hardware test | Firmware/GoldHEN, install, launch and logs | Not tested |

## Why the first PR is staged

The previous workflow checked the WinePS4 submodule and built host Wine only. It did not provision the PS4 sysroot or upstream-specific Mesa worktree, so it could not complete `app/build.sh all` and `app/package.sh` on a fresh runner. This repository keeps that limitation explicit rather than creating a green workflow that never produces the runtime PKG.

## Next engineering milestone

Implement and validate a reproducible ps4-kit bootstrap (PacBrew/OpenOrbis, libc++ and sysroot), then build the exact WinePS4-specific Mesa branch and remaining libraries. Measure runner disk usage before enabling the full job; use a larger/self-hosted runner if the dependency graph exceeds hosted-runner capacity. Only then connect the stages and publish the PKG artifact.


The first host build reached the final WinePS4 driver link and exposed PS4-only imports (`ps4_named_shm*` and Vulkan window hooks). The Linux host prerequisite now builds the driver in `WINEPS4_LITE` mode and supplies host-only shared-memory fallbacks; these edits are applied only to the temporary host build tree and are not part of the PS4 runtime sources.
