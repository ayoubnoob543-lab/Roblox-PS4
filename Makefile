SHELL := /usr/bin/env bash
.PHONY: check source-check wineps4-runtime
check: source-check
	bash -n scripts/build_wineps4.sh scripts/build_host_wine.sh scripts/check_source_pin.sh
source-check:
	bash scripts/check_source_pin.sh
wineps4-runtime:
	bash scripts/build_wineps4.sh
