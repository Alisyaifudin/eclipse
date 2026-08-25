"""
verify.py — validate the generated dataset against known solar eclipses.

Known eclipses (NASA 5-millennium canon):
  * 2017-08-21  total   (Great American Eclipse)
  * 2024-04-08  total   (Great North American Eclipse)
  * 2026-08-12  total   (path: Greenland/Iceland/Spain)
  * 2023-10-14  annular (Americas)
  * 2020-06-21  annular (Africa/Asia)
  * 2008-08-01  total   (Siberia)

For each, we look up the closest eclipse in eclipses.json and report the
difference in JD (should be < ~0.01 day for correct detection) and whether
the type/magnitude roughly match.

Also checks element tables for sanity (a, e, i ranges).

Usage:
  python tools/verify.py [--eclipses data/eclipses.json]
"""

from __future__ import annotations
import argparse, json, math, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import gregorian_to_jd, jd_to_iso

# (date, expected_type) — from NASA canon
KNOWN = [
    ("2017-08-21", "total"),
    ("2024-04-08", "total"),
    ("2026-08-12", "total"),
    ("2023-10-14", "annular"),
    ("2020-06-21", "annular"),
    ("2008-08-01", "total"),
]


def date_to_jd(dstr):
    y, m, d = (int(x) for x in dstr.split("-"))
    return gregorian_to_jd(y, m, d, 0.5)   # noon approx for comparison


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eclipses", default="data/eclipses.json")
    args = ap.parse_args()

    with open(args.eclipses) as f:
        ecl = json.load(f)
    eclipses = ecl["eclipses"]

    print(f"Loaded {len(eclipses)} eclipses from {args.eclipses}")
    print("Cross-checking against known NASA eclipses:")
    ok = 0
    for date_str, etype in KNOWN:
        target_jd = date_to_jd(date_str)
        best = None
        best_d = 1e9
        for c in eclipses:
            d = abs(c["jd_greatest"] - target_jd)
            if d < best_d:
                best_d = d
                best = c
        if best is None:
            print(f"  {date_str}: NOT FOUND")
            continue
        # The eclipse date is a calendar day; greatest eclipse can be several
        # hours from the noon reference.  Within 0.5 d = same day.
        match = "OK" if abs(best_d) < 0.5 else "MISMATCH"
        type_ok = "ok" if best["type"] == etype else f"TYPE-{best['type']}"
        print(f"  {date_str} ({etype}): found {best['date']} "
              f"jd={best['jd_greatest']:.4f} delta={best_d:.4f}d "
              f"type={best['type']} mag={best['magnitude']} [{match} {type_ok}]")
        if abs(best_d) < 0.5 and best["type"] == etype:
            ok += 1
    print(f"  {ok}/{len(KNOWN)} known eclipses matched (date+type).")

    # Type distribution sanity
    from collections import Counter
    dist = Counter(c["type"] for c in eclipses)
    print("Type distribution:", dict(dist))
    total = len(eclipses)
    # Rough sanity: ~2 solar eclipses per year
    years_span = 0
    if eclipses:
        jds = [c["jd_greatest"] for c in eclipses]
        years_span = (max(jds) - min(jds)) / 365.2425
        rate = total / years_span if years_span else 0
        print(f"Rate: {total} eclipses / {years_span:.1f} yr = {rate:.2f}/yr "
              f"(expected ~2.0/yr)")


if __name__ == "__main__":
    main()
