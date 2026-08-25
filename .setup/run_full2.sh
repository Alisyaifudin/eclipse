#!/bin/bash
cd /home/alisyaifudin/dev/js/eclipse
echo "===== FULL PIPELINE on de441 (year 0-4000) ====="
echo "[1/5] build_catalog..."
.setup/py tools/build_catalog.py --ephem data/ephem/de441.bsp --start 0 --end 4000 --out data/eclipses.json 2>&1 | tail -10
echo "[2/5] build_windows..."
.setup/py tools/build_windows.py --ephem data/ephem/de441.bsp --eclipses data/eclipses.json 2>&1 | tail -4
echo "[3/5] build_elements..."
.setup/py tools/build_elements.py --ephem data/ephem/de441.bsp --start 0 --end 4000 2>&1 | tail -6
echo "[4/5] build_index..."
.setup/py tools/build_index.py --dir data 2>&1 | tail -4
echo "[5/5] verify..."
.setup/py tools/verify.py --eclipses data/eclipses.json 2>&1 | tail -14
echo "===== PIPELINE DONE ====="
