SHELL := /usr/bin/env bash
.PHONY: check source-check wineps4-runtime
check: source-check
	for script in scripts/build_wineps4.sh scripts/build_host_wine.sh scripts/build_ps4_media.sh scripts/build_mesa_gl_ci.sh scripts/build_dotnet_tests_ci.sh scripts/package_wineps4_ci.sh scripts/check_source_pin.sh; do bash -n "$script"; done
	python3 -m py_compile scripts/create_mono_support_registry.py
	@tmp="$(mktemp)"; trap 'rm -f "$tmp"' EXIT; python3 scripts/create_mono_support_registry.py "$tmp"; \
	  grep -Fq '[Software\\Wine\\WinePS4\\MonoSupport\\10.4.1]' "$tmp"; \
	  grep -Fq 'dword:00082348' "$tmp"; grep -Fq 'ProductVersion' "$tmp"; \
	  test "$$(grep -c '^\[' "$$tmp")" -eq 25
source-check:
	bash scripts/check_source_pin.sh
wineps4-runtime:
	bash scripts/build_wineps4.sh
