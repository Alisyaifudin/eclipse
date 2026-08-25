"""
build_elements.py — extract osculating orbital elements for the frontend's
orbit/time-slider view.

Reads:  the JPL ephemeris directly
Writes: data/elements_earth.bin (Earth around Sun, MONTHLY)
        data/elements_moon.bin  (Moon around Earth, WEEKLY)

Element rows: jd, a, e, i, Omega, omega, nu  (all in deg except a in AU, e unitless)
  * M (mean anomaly) is NOT stored — the frontend reconstructs
        M(t) = M0 + n*(t - t0),  n = sqrt(GM/a^3)
    from the interpolated 'a' and solves Kepler's equation.  This is why the
    Moon's 13 deg/day motion needs no sub-weekly sampling.

Earth elements: around Sun (mu = GM_SUN)
Moon elements : around Earth (mu = GM_EARTH) — geocentric Moon vector

Usage:
  python tools/build_elements.py [--ephem data/ephem/de440.bsp] [--start 2000] [--end 2100]
"""

from __future__ import annotations
import argparse, os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (
    Ephem, NAIF_SUN, NAIF_EARTH, NAIF_MOON,
    GM_SUN_AU3_DAY2, GM_EARTH_AU3_DAY2,
    gregorian_to_jd, elements_from_state_np,
    equatorial_to_ecliptic,
)
from schema import write_elements


def _to_ecl(arr):
    """Rotate a (n,3) array of equatorial ICRF vectors to J2000 ecliptic."""
    out = np.empty_like(arr)
    for i in range(len(arr)):
        out[i] = equatorial_to_ecliptic(arr[i])
    return out


def build_elements(ephem, jd_start, jd_end, moon_step_days=7.0, earth_step_days=30.0):
    """Compute element tables. Returns (earth_el, moon_el) dicts with arrays."""
    t0 = time.time()

    # --- Earth around Sun, monthly ---
    n_earth = int((jd_end - jd_start) / earth_step_days) + 1
    jds_e = jd_start + np.arange(n_earth) * earth_step_days
    pos_e = np.empty((n_earth, 3)); vel_e = np.empty((n_earth, 3))
    for i, jd in enumerate(jds_e):
        st = ephem.state(NAIF_EARTH, jd)
        pos_e[i] = st[0:3]; vel_e[i] = st[3:6]
    # heliocentric
    pos_sun = np.empty((n_earth, 3))
    for i, jd in enumerate(jds_e):
        pos_sun[i] = ephem.state(NAIF_SUN, jd)[0:3]
    pos_e -= pos_sun
    # rotate to ecliptic frame before computing elements
    pos_e = _to_ecl(pos_e)
    vel_e = _to_ecl(vel_e)
    earth_el = elements_from_state_np(GM_SUN_AU3_DAY2, pos_e, vel_e)
    earth_el["jd"] = jds_e
    print(f"Earth elements: {n_earth} rows in {time.time()-t0:.1f}s")

    # --- Moon around Earth, weekly ---
    t1 = time.time()
    n_moon = int((jd_end - jd_start) / moon_step_days) + 1
    jds_m = jd_start + np.arange(n_moon) * moon_step_days
    pos_m = np.empty((n_moon, 3)); vel_m = np.empty((n_moon, 3))
    pos_e2 = np.empty((n_moon, 3))
    for i, jd in enumerate(jds_m):
        st_m = ephem.state(NAIF_MOON, jd)
        st_e = ephem.state(NAIF_EARTH, jd)
        pos_m[i] = st_m[0:3] - st_e[0:3]
        vel_m[i] = st_m[3:6] - st_e[3:6]
        pos_e2[i] = st_e[0:3]
    # rotate to ecliptic frame before computing elements
    pos_m = _to_ecl(pos_m)
    vel_m = _to_ecl(vel_m)
    moon_el = elements_from_state_np(GM_EARTH_AU3_DAY2, pos_m, vel_m)
    moon_el["jd"] = jds_m
    print(f"Moon elements: {n_moon} rows in {time.time()-t1:.1f}s")
    return earth_el, moon_el


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ephem", default="data/ephem/de440.bsp")
    ap.add_argument("--start", type=float, default=2000.0)
    ap.add_argument("--end", type=float, default=2100.0)
    ap.add_argument("--moon-step", type=float, default=7.0)
    ap.add_argument("--earth-step", type=float, default=30.0)
    ap.add_argument("--out-earth", default="data/elements_earth.bin")
    ap.add_argument("--out-moon", default="data/elements_moon.bin")
    args = ap.parse_args()

    ephem = Ephem(args.ephem)
    try:
        jd_start = gregorian_to_jd(int(args.start), 1, 1)
        jd_end = gregorian_to_jd(int(args.end)+1, 1, 1) - 1e-6
        earth_el, moon_el = build_elements(ephem, jd_start, jd_end,
                                           moon_step_days=args.moon_step,
                                           earth_step_days=args.earth_step)
        write_elements(args.out_earth, earth_el["jd"], earth_el)
        write_elements(args.out_moon, moon_el["jd"], moon_el)
        print(f"Wrote {args.out_earth} ({len(earth_el['jd'])} rows)")
        print(f"Wrote {args.out_moon} ({len(moon_el['jd'])} rows)")
        # sanity print
        for key in ["a","e","i","Omega","omega"]:
            v = moon_el[key]
            print(f"  moon {key}: min={np.nanmin(v):.6f} max={np.nanmax(v):.6f}")
    finally:
        ephem.close()


if __name__ == "__main__":
    main()
