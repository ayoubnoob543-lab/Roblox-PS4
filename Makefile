SHELL := /usr/bin/env bash
.PHONY: check source-check wineps4-runtime
check: source-check
	for script in scripts/build_wineps4.sh scripts/build_host_wine.sh scripts/build_ps4_media.sh scripts/build_mesa_gl_ci.sh scripts/build_dotnet_tests_ci.sh scripts/package_wineps4_ci.sh scripts/check_source_pin.sh; do bash -n "$$script"; done
	python3 -m py_compile scripts/patch_wine_mono_ci.py
	@tmpdir="$$(mktemp -d)"; trap 'rm -rf "$$tmpdir"' EXIT; cp vendor/WinePS4/scripts/fetch-addons.sh "$$tmpdir/fetch-addons.sh"; \
	  python3 scripts/patch_wine_mono_ci.py "$$tmpdir/fetch-addons.sh"; bash -n "$$tmpdir/fetch-addons.sh"; \
	  grep -Fq 'WINEPS4_MANUAL_DOTNET_FAKEDLLS' "$$tmpdir/fetch-addons.sh"; \
	  grep -Fq 'INSTALLFAKEDLLS64' "$$tmpdir/fetch-addons.sh"
source-check:
	bash scripts/check_source_pin.sh
wineps4-runtime:
	bash scripts/build_wineps4.sh
