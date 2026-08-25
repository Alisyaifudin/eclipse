# Solar eclipse dataset pipeline (v1, pure JPL ephemeris)
# Targets: deps, catalog, windows, elements, index, verify, all, clean

PY := .setup/py
EPHEM := data/ephem/de441.bsp
YEAR_START := 0
YEAR_END := 4000

all: index verify

deps:
	@mkdir -p data/ephem data
	@echo "Downloading DE441 (3.15 GB, resume-capable)..."
	curl -C - -o $(EPHEM) https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de441.bsp

catalog: $(EPHEM)
	$(PY) tools/build_catalog.py --ephem $(EPHEM) --start $(YEAR_START) --end $(YEAR_END) --out data/eclipses.json

windows: data/eclipses.json
	$(PY) tools/build_windows.py --ephem $(EPHEM) --eclipses data/eclipses.json

elements: $(EPHEM)
	$(PY) tools/build_elements.py --ephem $(EPHEM) --start $(YEAR_START) --end $(YEAR_END)

index: catalog windows elements
	$(PY) tools/build_index.py --dir data

verify: data/eclipses.json
	$(PY) tools/verify.py --eclipses data/eclipses.json

clean:
	rm -f data/eclipses.json data/windows.bin data/windows_index.json 	      data/elements_earth.bin data/elements_moon.bin data/index.json 	      data/catalog_candidates.json data/meta.json data/test_eclipses*.json

.PHONY: all deps catalog windows elements index verify clean
