"""
build_catalog.py — detect solar eclipses from the JPL ephemeris.

Method (pure geometry, no N-body simulation):
  1. Sample Sun/Earth/Moon barycentric positions daily across the span.
  2. Compute the Sun-Earth and Moon-Earth vectors; a solar eclipse can occur
     only near *new moon*: Moon-Earth nearly anti-parallel to Sun-Earth
     (elongation angle near 180 deg) AND the Moon near the ecliptic plane
     (small latitude, i.e. near a node).
  3. Around each candidate, refine with bisection (or direct sub-day queries)
     to find the instant of maximum alignment (greatest eclipse).
  4. Compute magnitude/gamma/type using Besselian-style geometry:
       - gamma  = perpendicular distance of the Moon's shadow axis from Earth
                  center, in Earth equatorial radii
       - umbra radius at Earth distance -> total/annular/partial/hybrid
       - magnitude = fraction of Sun's diameter covered at greatest eclipse
  5. Emit eclipses.json (the index) and a candidate CSV for debugging.

Outputs:
  data/catalog_candidates.json  — raw candidates (for debugging/inspection)
  data/eclipses.json            — final index consumed by the frontend

Usage:
  python tools/build_catalog.py [--ephem data/ephem/de441.bsp] [--start 0] [--end 4000]
"""

from __future__ import annotations
import argparse, json, math, os, sys, time
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (
    Ephem, NAIF_SUN, NAIF_EARTH, NAIF_MOON,
    AU_KM, R_SUN_KM, R_MOON_KM, R_EARTH_EQ_KM,
    JD_J2000, gregorian_to_jd, jd_to_iso, norm,
    equatorial_to_ecliptic, delta_t_table,
)
from schema import write_meta, build_meta, write_windows


# ---------------------------------------------------------------------------
# Geometry helpers (Besselian-style, geocentric)
# ---------------------------------------------------------------------------
def elongation_and_latitude(sun_e, moon_e):
    """Given geocentric Sun and Moon vectors (AU, equatorial ICRF), return:
       elong  : Sun-Moon elongation angle (deg) [0 = new moon (Moon between
                Sun and Earth); 180 = full moon]
       lat_m  : Moon's ECLIPTIC latitude (deg, abs) [0 = on ecliptic/near node]
    """
    s = sun_e / np.linalg.norm(sun_e)
    m = moon_e / np.linalg.norm(moon_e)
    cos_el = float(np.dot(s, m))
    cos_el = max(-1.0, min(1.0, cos_el))
    elong = math.degrees(math.acos(cos_el))
    # Moon's ecliptic latitude: rotate the Moon direction to the ecliptic
    # frame first (SPK is equatorial ICRF); then z gives sin(ecliptic lat).
    m_ecl = equatorial_to_ecliptic(m)
    lat_m = math.degrees(math.asin(max(-1.0, min(1.0, m_ecl[2]))))
    return elong, abs(lat_m)


def find_new_moon_days(ephem, jd_start, jd_end, step_days=1.0):
    """Scan daily; yield (day_before, day_after) brackets around each new
    moon, detected as a local minimum of the Sun-Moon elongation angle near
    0 deg.  The Moon's elongation dips to <20 deg then rises; we return the
    (day before min, day after min) pair for refinement."""
    # collect daily elongations first (3-day window look-ahead)
    jds = []
    elongs = []
    jd = jd_start
    THRESH = 20.0
    while jd <= jd_end:
        se = ephem.state(NAIF_SUN, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
        me = ephem.state(NAIF_MOON, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
        elong, _ = elongation_and_latitude(se, me)
        jds.append(jd); elongs.append(elong)
        jd += step_days
    for i in range(1, len(elongs)-1):
        if elongs[i] < elongs[i-1] and elongs[i] < elongs[i+1] and elongs[i] < THRESH:
            yield jds[i-1], jds[i+1]


def refine_new_moon(ephem, jd_lo, jd_hi, tol_days=1e-4):
    """Bisect to find the exact new-moon instant (minimum elongation, ~0 deg)
    in [jd_lo, jd_hi].  Returns (jd_newmoon, elong_min)."""
    def f(jd):
        se = ephem.state(NAIF_SUN, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
        me = ephem.state(NAIF_MOON, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
        elong, _ = elongation_and_latitude(se, me)
        return elong
    # Find the minimum of elong in the bracket via golden-section-ish bisect:
    # because elong dips to a min at new moon, use ternary search.
    a, b = jd_lo, jd_hi
    for _ in range(40):
        m1 = a + (b - a)/3.0
        m2 = b - (b - a)/3.0
        if f(m1) < f(m2):
            b = m2
        else:
            a = m1
    jm = 0.5*(a + b)
    return jm, f(jm)


def new_moon_latitude(ephem, jd_newmoon):
    """Moon's ECLIPTIC latitude at new moon (deg, signed)."""
    me = ephem.state(NAIF_MOON, jd_newmoon)[0:3] - ephem.state(NAIF_EARTH, jd_newmoon)[0:3]
    m = me / np.linalg.norm(me)
    m_ecl = equatorial_to_ecliptic(m)
    return math.degrees(math.asin(max(-1.0, min(1.0, m_ecl[2]))))


def besselian_gamma_umbra(ephem, jd):
    """Compute gamma (shadow-axis offset from Earth center, in Earth radii)
    and umbra radius (km) at the Earth's distance, at a given JD.

    Geometry (geocentric, Besselian-style):
      Sun at S, Moon at M (vectors from Earth center).
      Shadow axis = line through S and M.
      gamma = |perpendicular distance from Earth center to axis| / R_earth
      Umbra cone: apex at distance L = D_me * R_sun / (R_sun - R_moon) from
      the Moon; radius at Earth's distance = R_moon * (1 - D_me/L).
    """
    sun_e = ephem.state(NAIF_SUN, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]
    moon_e = ephem.state(NAIF_MOON, jd)[0:3] - ephem.state(NAIF_EARTH, jd)[0:3]

    D_me = np.linalg.norm(moon_e)   # AU  (Earth-Moon)
    D_se = np.linalg.norm(sun_e)    # AU  (Earth-Sun)

    # Shadow axis: line through the Sun and Moon positions (AU vectors from
    # Earth center).  Direction from Moon toward Sun.
    axis = sun_e - moon_e
    axis = axis / np.linalg.norm(axis)

    # Perpendicular distance from Earth center (origin) to the axis line.
    # The line passes through point moon_e with direction axis; the distance
    # from the origin is |moon_e x axis|.  This is the Besselian gamma.
    offset = np.cross(moon_e, axis)
    gamma_km = np.linalg.norm(offset) * AU_KM
    gamma = gamma_km / R_EARTH_EQ_KM

    # Angular radii (radians) as seen from Earth (correct distances!)
    ang_sun  = R_SUN_KM  / (D_se * AU_KM)   # from Earth-Sun distance
    ang_moon = R_MOON_KM / (D_me * AU_KM)   # from Earth-Moon distance

    # Umbra cone: the umbra apex is where the Sun and Moon disks just touch
    # as seen from the Moon; cone half-angle = ang_moon - ang_sun (radians)
    # using the APPARENT radii from Earth.  Umbra radius at Earth:
    #   r_umbra = D_me * (ang_moon - ang_sun)   [AU]
    #   positive -> umbra reaches Earth (total), negative -> annular.
    r_umbra_au = D_me * (ang_moon - ang_sun)
    r_umbra_km = r_umbra_au * AU_KM
    return gamma, r_umbra_km, D_me, ang_moon, ang_sun


def eclipse_magnitude(gamma, r_umbra_km, D_me, ang_sun, ang_moon):
    """Eclipse magnitude (fraction of Sun's diameter covered at greatest
    eclipse).

    For a CENTRAL eclipse (|gamma| <= 1), the shadow axis passes through
    Earth's disk, so at the axis the two disks are exactly concentric and
    the magnitude is simply (ang_moon + ang_sun)/(2*ang_sun) — >= 1 for
    total/annular.  (For total it's >1; for annular it's <1 but still
    "central".)

    For a PARTIAL eclipse (|gamma| > 1), the axis misses Earth; the max
    magnitude occurs at the limb, where the angular separation of the two
    disk centers is (gamma - 1)*R_earth/D_me, so
        mag = (ang_moon + ang_sun - limb_off) / (2*ang_sun)
    falling to 0 at gamma ~ 1.55 (the edge of visibility).
    """
    if abs(gamma) <= 1.0:
        mag = (ang_moon + ang_sun) / (2.0 * ang_sun)
    else:
        limb_off = (abs(gamma) - 1.0) * R_EARTH_EQ_KM / (D_me * AU_KM)
        mag = (ang_moon + ang_sun - limb_off) / (2.0 * ang_sun)
    return max(0.0, min(1.2, mag))


def classify(gamma, r_umbra_km, D_me, ang_moon, ang_sun):
    """Return eclipse type: total / annular / hybrid / partial.

    Uses the shadow-axis geometry: if |gamma| > ~1 the axis misses Earth
    entirely -> partial.  Otherwise central: total if the umbra reaches
    Earth's surface (r_umbra > 0), annular if the umbra apex falls short
    (r_umbra < 0).  Hybrid (total -> annular along the path) is treated as
    its dominant type by the sign at greatest eclipse.
    """
    if abs(gamma) > 1.05:
        return "partial"
    if r_umbra_km > 0.0:
        return "total"
    return "annular"


# ---------------------------------------------------------------------------
# Main detection
# ---------------------------------------------------------------------------
def detect_candidates(ephem, jd_start, jd_end, lat_threshold_deg=1.6,
                      step_days=1.0, verbose=True):
    """Full scan: returns list of dicts for each eclipse."""
    candidates = []
    t0 = time.time()
    # pass 1: find new-moon days (daily scan)
    new_moons = list(find_new_moon_days(ephem, jd_start, jd_end, step_days))
    if verbose:
        print(f"[pass1] {len(new_moons)} new-moon brackets in {time.time()-t0:.1f}s")

    # pass 2: refine each new moon, check gamma (shadow-axis offset), geometry
    t1 = time.time()
    eclipse_id = 1
    # Gamma is the true eclipse criterion: a solar eclipse is visible when the
    # Moon's shadow axis passes within ~1.55 Earth radii of Earth's center.
    gamma_limit = 1.55
    for (lo, hi) in new_moons:
        jd_nm, _ = refine_new_moon(ephem, lo, hi)
        lat = new_moon_latitude(ephem, jd_nm)
        gamma, r_umbra_km, D_me, ang_moon, ang_sun = besselian_gamma_umbra(ephem, jd_nm)
        if abs(gamma) > gamma_limit:
            continue
        etype = classify(gamma, r_umbra_km, D_me, ang_moon, ang_sun)
        mag = eclipse_magnitude(gamma, r_umbra_km, D_me, ang_sun, ang_moon)
        if mag <= 0.0:
            continue
        candidates.append({
            "id": eclipse_id,
            "type": etype,
            "jd_greatest": round(jd_nm, 6),
            "date": jd_to_iso(jd_nm),
            "gamma": round(gamma, 4),
            "magnitude": round(mag, 4),
            "lat_moon": round(lat, 4),
            "umbra_km": round(r_umbra_km, 1),
        })
        eclipse_id += 1
    if verbose:
        print(f"[pass2] {len(candidates)} eclipse candidates in {time.time()-t1:.1f}s")
        from collections import Counter
        print("  by type:", dict(Counter(c["type"] for c in candidates)))
    return candidates


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ephem", default="data/ephem/de440.bsp")
    ap.add_argument("--start", type=float, default=2000.0)
    ap.add_argument("--end", type=float, default=2100.0)
    ap.add_argument("--lat-threshold", type=float, default=1.6)
    ap.add_argument("--out", default="data/eclipses.json")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    ephem = Ephem(args.ephem)
    try:
        t0 = time.time()
        jd_start = gregorian_to_jd(int(args.start), 1, 1)
        jd_end   = gregorian_to_jd(int(args.end)+1, 1, 1) - 1e-6
        print(f"Scanning {args.start:.0f}-{args.end:.0f} (JD {jd_start:.2f}..{jd_end:.2f})")
        cands = detect_candidates(ephem, jd_start, jd_end,
                                  lat_threshold_deg=args.lat_threshold,
                                  verbose=True)
        print(f"Total eclipses found: {len(cands)} in {time.time()-t0:.1f}s")
        # Save raw candidates
        with open("data/catalog_candidates.json", "w") as f:
            json.dump(cands, f, indent=1)
        # Build final eclipses.json (no windows yet — placeholder offsets)
        ecl = {"eclipses": cands}
        with open(args.out, "w") as f:
            json.dump(ecl, f, indent=1)
        print(f"Wrote {args.out}")
        # Print a few
        for c in cands[:5]:
            print(f"  #{c['id']} {c['date']} {c['type']} mag={c['magnitude']} gamma={c['gamma']}")
        # Quick meta (windows to be filled by build_windows)
        meta = build_meta(args.ephem, jd_start, jd_end, len(cands),
                          earth_rows=0, moon_rows=0,
                          window_count=0, window_bytes=0,
                          delta_t=delta_t_table(int(args.start), int(args.end)),
                          sampling={"daily_step_days": 1.0})
        write_meta("data/meta.json", meta)
        print("Wrote data/meta.json (placeholder windows)")
    finally:
        ephem.close()


if __name__ == "__main__":
    main()
