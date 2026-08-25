#!/bin/bash
# Wait for de441.bsp to finish downloading, then run the full pipeline.
cd /home/alisyaifudin/dev/js/eclipse
TARGET=data/ephem/de441.bsp
SIZE=3307878400

echo "[watcher] waiting for de441.bsp to reach full size..."
while [ "$(stat -c%s "$TARGET" 2>/dev/null)" -lt "$SIZE" ]; do
  sleep 30
done
# give curl a moment to finish writing
sleep 5
echo "[watcher] de441.bsp complete: $(stat -c%s "$TARGET") bytes"

echo "[watcher] Step 1/4: build_catalog (0-4000)..."
.setup/py tools/build_catalog.py --ephem data/ephem/de441.bsp --start 0 --end 4000 --out data/eclipses.json 2>&1 | tail -8

echo "[watcher] Step 2/4: build_windows..."
.setup/py tools/build_windows.py --ephem data/ephem/de441.bsp --eclipses data/eclipses.json 2>&1 | tail -4

echo "[watcher] Step 3/4: build_elements..."
.setup/py tools/build_elements.py --ephem data/ephem/de441.bsp --start 0 --end 4000 2>&1 | tail -6

echo "[watcher] Step 4/4: build_index..."
.setup/py tools/build_index.py --dir data 2>&1 | tail -4

echo "[watcher] verify..."
.setup/py tools/verify.py --eclipses data/eclipses.json 2>&1 | tail -12

echo "[watcher] FULL PIPELINE DONE"
