"""
build_windows.py — generate dense Sun/Moon positions (geocentric) around each
eclipse, at 1-minute steps over a configurable window, for the frontend to
derive the umbra/penumbra ground path via Besselian geometry.

Reads:  data/eclipses.json (from build_catalog)
Writes: data/windows.bin        (dense rows, all eclipses concatenated)
        data/windows_index.json (per-eclipse offset/length/count in windows.bin)

The frontend needs ONLY Sun & Moon geocentric positions to compute the shadow
path on a rotating oblate Earth:
  - shadow axis  = line through Sun and Moon
  - umbra/penumbra cone radii from Sun/Moon radii + their distances
  - intersect with Earth ellipsoid (rotating) -> lat/lon path

Usage:
  python tools/build_windows.py [--ephem data/ephem/de440.bsp] [--step-min 1] [--window-h 2.5]
"""

from __future__ import annotations
import argparse, json, math, os, struct, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Ephem, NAIF_SUN, NAIF_EARTH, NAIF_MOON, AU_KM
from schema import WINDOW_FMT, WINDOW_SIZE


def build_windows(ephem, eclipses, step_min=1.0, window_h=2.5, verbose=True):
    """For each eclipse, sample Sun/Moon geocentric positions from
    jd_greatest - window_h/2 to +window_h/2 at step_min. Returns:
      (all_rows, index_list) where all_rows is (n,7) [jd, sun3, moon3]
    """
    step_days = step_min / 1440.0
    half = window_h / 24.0 / 2.0
    all_rows = []
    index = []
    t0 = time.time()
    for i, ec in enumerate(eclipses):
        jd0 = ec["jd_greatest"]
        jd_start = jd0 - half
        jd_end = jd0 + half
        n = int(round((jd_end - jd_start) / step_days)) + 1
        rows = np.empty((n, 7))
        jds = jd_start + np.arange(n) * step_days
        for k, jd in enumerate(jds):
            se = ephem.state(NAIF_SUN, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
            me = ephem.state(NAIF_MOON, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
            rows[k] = (jd, se[0], se[1], se[2], me[0], me[1], me[2])
        start_row = len(all_rows)
        all_rows.append(rows)
        index.append({
            "id": ec["id"],
            "jd": jd0,
            "start_jd": jd_start,
            "end_jd": jd_end,
            "step_min": step_min,
            "count": n,
            "byte_offset": 12 + start_row * WINDOW_SIZE,
            "byte_length": n * WINDOW_SIZE,
        })
        if verbose and (i+1) % 1000 == 0:
            print(f"  ...{i+1}/{len(eclipses)} ({time.time()-t0:.0f}s)")
    all_rows = np.concatenate(all_rows, axis=0) if all_rows else np.empty((0,7))
    return all_rows, index


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ephem", default="data/ephem/de440.bsp")
    ap.add_argument("--eclipses", default="data/eclipses.json")
    ap.add_argument("--step-min", type=float, default=1.0)
    ap.add_argument("--window-h", type=float, default=2.5)
    ap.add_argument("--out", default="data/windows.bin")
    ap.add_argument("--index-out", default="data/windows_index.json")
    args = ap.parse_args()

    with open(args.eclipses) as f:
        ecl = json.load(f)
    eclipses = ecl["eclipses"]
    print(f"Processing {len(eclipses)} eclipses (step={args.step_min}min, window=±{args.window_h/2:.1f}h)")

    ephem = Ephem(args.ephem)
    try:
        t0 = time.time()
        rows, index = build_windows(ephem, eclipses,
                                    step_min=args.step_min,
                                    window_h=args.window_h)
        print(f"Built {len(rows):,} dense rows in {time.time()-t0:.1f}s")
        # write binary
        st = struct.Struct("<" + WINDOW_FMT)
        with open(args.out, "wb") as f:
            f.write(struct.pack("<4sII", b"WIN1", 1, len(rows)))
            for row in rows:
                f.write(st.pack(*[float(x) for x in row]))
        nbytes = 12 + len(rows) * WINDOW_SIZE
        print(f"Wrote {args.out}: {len(rows):,} rows, {nbytes/1e6:.1f} MB")
        with open(args.index_out, "w") as f:
            json.dump({"count": len(index), "windows": index}, f, indent=1)
        print(f"Wrote {args.index_out}")
    finally:
        ephem.close()


if __name__ == "__main__":
    main()
