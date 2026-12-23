SHELL := /usr/bin/env bash
.PHONY: check source-check wineps4-runtime
check: source-check
	for script in scripts/build_wineps4.sh scripts/build_host_wine.sh scripts/build_ps4_media.sh scripts/check_source_pin.sh; do bash -n "$$script"; done
source-check:
	bash scripts/check_source_pin.sh
wineps4-runtime:
	bash scripts/build_wineps4.sh
