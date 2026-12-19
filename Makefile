PYTHON ?= python3

.PHONY: build foxkeyring clean verify

foxkeyring:
	$(PYTHON) tools/make_foxkeyring.py assets/foxkeyring

build: foxkeyring
	$(PYTHON) scripts/build_port.py
	$(PYTHON) scripts/build_fixed.py
	$(PYTHON) scripts/build_fixed2.py
	$(PYTHON) scripts/build_fixed3.py
	$(PYTHON) scripts/build_final.py

verify:
	sha256sum out/OrangeFox-R12.0_0-Unofficial-fogona-3541-decrypt.img

clean:
	rm -rf out
