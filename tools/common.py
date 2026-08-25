"""
common.py — shared SPK reading, coordinate transforms, osculating elements.

Eclipse data pipeline v1 (pure JPL ephemeris, no N-body simulation).

Conventions (kept identical everywhere, documented in meta.json):
  * Frame:  Barycentric J2000 ecliptic, ecliptic-of-J2000 reference plane.
  * Units:  distance in AU, time in Julian Days (JD, TDB), angles in degrees
            for elements; internal vectors in AU.
  * Time:   all JD are TDB Julian Date. Delta-T (TT-UT1) is provided as a
            yearly table in meta.json for the frontend's longitude/clock math;
            it does NOT enter any orbital computation here.
"""

from __future__ import annotations

import math
import struct
import numpy as np
from dataclasses import dataclass, field


class OutOfRangeError(Exception):
    """Raised when a state is requested outside any SPK segment's coverage."""


# ---------------------------------------------------------------------------
# Constants (J2000, IAU / JPL DE)
# ---------------------------------------------------------------------------
AU_KM       = 149597870.7        # km per AU
KM_PER_AU   = AU_KM
C_LIGHT     = 173.144632674240  # AU/day (for reference only)

GM_SUN_AU3_DAY2   = 0.0002959122082855911   # heliocentric GM (Sun)
GM_EARTH_AU3_DAY2 = 8.887692446063294e-10   # Earth GM
GM_MOON_AU3_DAY2  = 1.093189390382222e-11   # Moon GM
GM_EARTH_MOON_AU3_DAY2 = GM_EARTH_AU3_DAY2 + GM_MOON_AU3_DAY2

# Body radii (km)
R_SUN_KM   = 696000.0
R_MOON_KM  = 1737.4
R_EARTH_EQ_KM  = 6378.137
R_EARTH_POL_KM = 6356.752
EARTH_FLATTENING = 1.0 - R_EARTH_POL_KM / R_EARTH_EQ_KM   # 0.0033528...

# Earth Rotation Angle (IAU 2006): ERA = 2*pi*(0.7790572732640 + 1.00273781191135448 * Tu)
# where Tu = (UT1 - 2451545.0). We expose these constants in meta.json.
ERA_C0 = 0.7790572732640
ERA_C1 = 1.00273781191135448
JD_J2000 = 2451545.0

# SPK body NAIF IDs
NAIF_SUN    = 10
NAIF_EARTH  = 399
NAIF_MOON   = 301

# ---------------------------------------------------------------------------
# JPL SPK reading via jplephem (memory-mapped, O(1) queries)
# ---------------------------------------------------------------------------
class Ephem:
    """Thin wrapper over jplephem SPK kernel(s).

    Returns states in the *barycentric* J2000 ecliptic frame (AU, AU/day).
    Handles kernels where Earth/Moon are stored geocentric (de440.bsp:
    segments (3,399)/(3,301)) by adding the center's barycentric state.
    """

    def __init__(self, kernel_path):
        from jplephem.spk import SPK
        self.spk = SPK.open(kernel_path)
        # Index every segment by (center, target); a target may appear in
        # multiple segments (de441 has two epochs: -13000..1969 and
        # 1969..17191, with Earth/Moon geocentric in the first epoch and
        # barycentric in the second).  We route by query time.
        self.segments = {}
        for seg in self.spk.segments:
            self.segments.setdefault((seg.center, seg.target), []).append(seg)

    def close(self):
        self.spk.close()

    def _resolve(self, target_naif, jd):
        """Return (segment, center_naif) for target at time jd.

        Searches all segments whose (center, target) matches, preferring
        barycentric (center 0) and picking the segment whose JD range
        contains jd.  Falls back to any segment covering jd.
        """
        candidates = []
        for (center, tgt), segs in self.segments.items():
            if tgt != target_naif:
                continue
            for seg in segs:
                if seg.start_jd <= jd <= seg.end_jd:
                    candidates.append((seg, center))
        if not candidates:
            raise OutOfRangeError(
                "no SPK segment for target %d at JD %.1f" % (target_naif, jd))
        # prefer barycentric center 0
        candidates.sort(key=lambda c: (c[1] != 0))
        return candidates[0]

    def state(self, target_naif, jd, center_naif=None):
        """Barycentric (x,y,z,vx,vy,vz) of target at JD, in AU & AU/day."""
        if center_naif is None:
            seg, center = self._resolve(target_naif, jd)
        else:
            segs = self.segments.get((center_naif, target_naif), [])
            seg = next((s for s in segs if s.start_jd <= jd <= s.end_jd), None)
            if seg is None:
                raise OutOfRangeError(
                    "no SPK segment center=%d target=%d at JD %.1f" %
                    (center_naif, target_naif, jd))
            center = center_naif
        pos_km, vel_km = seg.compute_and_differentiate(jd)
        state = np.empty(6)
        state[0:3] = np.asarray(pos_km) / AU_KM
        state[3:6] = np.asarray(vel_km) / AU_KM
        if center is not None and center != 0:
            cstate = self.state(center, jd)   # recurse to barycentric
            state[0:3] += cstate[0:3]
            state[3:6] += cstate[3:6]
        return state

    def position(self, target_naif, jd):
        return self.state(target_naif, jd)[0:3]

    def sun_earth_moon_states(self, jd):
        return {
            "sun":   self.state(NAIF_SUN,   jd),
            "earth": self.state(NAIF_EARTH, jd),
            "moon":  self.state(NAIF_MOON,  jd),
        }

    def positions_bulk(self, target_naif, jds):
        n = len(jds)
        out = np.empty((n, 3))
        for i, jd in enumerate(jds):
            out[i] = self.position(target_naif, jd)
        return out

    def time_bounds(self, target_naif=NAIF_EARTH, jd=JD_J2000):
        seg, _ = self._resolve(target_naif, jd)
        return (seg.start_jd, seg.end_jd)


# ---------------------------------------------------------------------------
# Vector / frame helpers
# ---------------------------------------------------------------------------
def norm(v):
    return math.sqrt(v[0]*v[0] + v[1]*v[1] + v[2]*v[2])

def cross(a, b):
    return np.array([a[1]*b[2]-a[2]*b[1],
                     a[2]*b[0]-a[0]*b[2],
                     a[0]*b[1]-a[1]*b[0]])

def obliquity_j2000():
    """Mean obliquity of the ecliptic at J2000 (radians), IAU 1976."""
    return math.radians(23.4392911)

def ecliptic_to_equatorial(v_ecl):
    """Rotate J2000 ecliptic vector to J2000 equatorial (ICRF-like)."""
    eps = obliquity_j2000()
    ce, se = math.cos(eps), math.sin(eps)
    x, y, z = v_ecl
    return np.array([x,
                     ce*y - se*z,
                     se*y + ce*z])

def equatorial_to_ecliptic(v_eq):
    """Rotate J2000 equatorial (ICRF) vector to J2000 ecliptic.

    JPL DE SPK kernels are in the ICRF/J2000 equatorial frame; eclipse
    geometry (Besselian elements, lunar node) is done in the ecliptic frame.
    This is the inverse of ecliptic_to_equatorial.
    """
    eps = obliquity_j2000()
    ce, se = math.cos(eps), math.sin(eps)
    x, y, z = v_eq
    return np.array([x,
                     ce*y + se*z,
                     -se*y + ce*z])

# ---------------------------------------------------------------------------
# Osculating orbital elements (J2000 ecliptic frame)
# ---------------------------------------------------------------------------
def elements_from_state(mu, r_vec, v_vec):
    """Classical osculating elements from position (AU) & velocity (AU/day).

    Returns dict with keys a,e,i,Omega,omega,nu (degrees), and p, energy.
    Standard algorithm: angular momentum -> eccentricity vector -> node.
    """
    r = norm(r_vec)
    v = norm(v_vec)
    h_vec = cross(r_vec, v_vec)
    h = norm(h_vec)
    n_vec = np.array([-h_vec[1], h_vec[0], 0.0])
    n = norm(n_vec)
    r_dot_v = float(np.dot(r_vec, v_vec))
    e_vec = ( (v*v - mu/r) * r_vec - r_dot_v * v_vec ) / mu
    e = norm(e_vec)
    energy = v*v/2.0 - mu/r
    if abs(energy) < 1e-12:
        a = float("inf")
    else:
        a = -mu / (2.0*energy)
    i = math.degrees(math.acos(max(-1.0, min(1.0, h_vec[2]/h))))
    if n > 1e-14:
        Omega = math.degrees(math.atan2(n_vec[1], n_vec[0])) % 360.0
    else:
        Omega = 0.0
    if e > 1e-10 and n > 1e-14:
        cosw = float(np.dot(n_vec, e_vec)) / (n * e)
        w = math.degrees(math.acos(max(-1.0, min(1.0, cosw))))
        if e_vec[2] < 0:
            w = 360.0 - w
    else:
        w = 0.0
    if e > 1e-10:
        cosnu = float(np.dot(e_vec, r_vec)) / (e * r)
        nu = math.degrees(math.acos(max(-1.0, min(1.0, cosnu))))
        if r_dot_v < 0:
            nu = 360.0 - nu
    else:
        cosnu = float(np.dot(n_vec, r_vec)) / (n * r) if n > 1e-14 else 1.0
        nu = math.degrees(math.acos(max(-1.0, min(1.0, cosnu))))
    return {
        "a": a, "e": e, "i": i, "Omega": Omega, "omega": w, "nu": nu,
        "h": h, "p": a*(1-e*e) if math.isfinite(a) else h*h/mu,
    }

def elements_from_state_np(mu, pos, vel):
    """Vectorized version: pos, vel are (n,3) arrays. Returns dict of arrays."""
    r = np.linalg.norm(pos, axis=1)
    v = np.linalg.norm(vel, axis=1)
    h_vec = np.cross(pos, vel)
    h = np.linalg.norm(h_vec, axis=1)
    n_vec = np.stack([-h_vec[:,1], h_vec[:,0], np.zeros_like(h)], axis=1)
    n = np.linalg.norm(n_vec, axis=1)
    r_dot_v = np.einsum("ij,ij->i", pos, vel)
    e_vec = ((v*v - mu/r)[:,None]*pos - r_dot_v[:,None]*vel) / mu
    e = np.linalg.norm(e_vec, axis=1)
    energy = v*v/2.0 - mu/r
    a = np.where(np.abs(energy) < 1e-12, np.inf, -mu/(2.0*energy))
    i = np.degrees(np.arccos(np.clip(h_vec[:,2]/h, -1, 1)))
    Omega = np.where(n > 1e-14,
                     np.mod(np.degrees(np.arctan2(n_vec[:,1], n_vec[:,0])), 360.0),
                     0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        cosw = np.sum(n_vec*e_vec, axis=1)/(n*e)
        w = np.degrees(np.arccos(np.clip(cosw, -1, 1)))
        w = np.where(e_vec[:,2] < 0, 360.0 - w, w)
        w = np.where((e < 1e-10) | (n < 1e-14), 0.0, w)
        cosnu = np.sum(e_vec*pos, axis=1)/(e*r)
        nu = np.degrees(np.arccos(np.clip(cosnu, -1, 1)))
        nu = np.where(r_dot_v < 0, 360.0 - nu, nu)
        nu = np.where(e < 1e-10, 0.0, nu)
    return {"a": a, "e": e, "i": i, "Omega": Omega, "omega": w, "nu": nu}


# ---------------------------------------------------------------------------
# Earth rotation angle (IAU 2006) — for the frontend's globe rotation
# ---------------------------------------------------------------------------
def earth_rotation_angle_rad(jd_ut1):
    """ERA (radians) for a UT1 JD. Returns angle in [0, 2pi)."""
    tu = jd_ut1 - JD_J2000
    era = 2.0*math.pi * (ERA_C0 + ERA_C1*tu)
    return era % (2.0*math.pi)


# ---------------------------------------------------------------------------
# Delta-T (TT - UT1) table, Espenak & Meeus (2006) polynomial fit, yearly.
# ---------------------------------------------------------------------------
def _delta_t_poly(year):
    """Espenak-Meeus delta-T polynomial (seconds)."""
    y = year
    if y < -500:
        u = (y - 1820.0)/100.0
        return -20.0 + 32.0*u*u
    elif y < 500:
        u = y/100.0
        return 10583.6 + u*(-1014.41 + u*(33.78311 + u*(5.952053 +
               u*(-0.1798452 + u*(0.022174192 + u*0.0090316521)))))
    elif y < 1600:
        u = (y - 1000.0)/100.0
        return 1574.2 + u*(-556.01 + u*(71.23472 + u*(0.319781 +
               u*(-0.8503463 + u*(-0.005050998 + u*0.0083572073)))))
    elif y < 1700:
        t = y - 1600.0
        return 120.0 + t*(-0.9808 + t*(-0.01532 + t/7129.0))
    elif y < 1800:
        t = y - 1700.0
        return 8.83 + t*(0.1603 + t*(-0.0059285 + t*(0.00013336 - t/1174000.0)))
    elif y < 1860:
        t = y - 1800.0
        return 13.72 + t*(-0.332447 + t*(0.0068612 + t*(0.0041116 +
               t*(-0.00037436 + t*(0.0000121272 + t*(-0.0000001699 + t*0.000000000875))))))
    elif y < 1900:
        t = y - 1860.0
        return 7.62 + t*(0.5737 + t*(-0.251754 + t*(0.01680668 +
               t*(-0.0004473624 + t/233174.0))))
    elif y < 1920:
        t = y - 1900.0
        return -2.79 + t*(1.494119 + t*(-0.0598939 + t*(0.0061966 - t*0.000197)))
    elif y < 1941:
        t = y - 1920.0
        return 21.20 + t*(0.84493 + t*(-0.076100 + t*0.0020936))
    elif y < 1961:
        t = y - 1950.0
        return 29.07 + t*(0.407 + t*(-0.2262333 + t*(0.008492 - t*0.000111)))
    elif y < 1986:
        t = y - 1975.0
        return 45.45 + t*(1.067 + t*(-0.0054 - t*0.000102))
    elif y < 2005:
        t = y - 2000.0
        return 63.86 + t*(0.3345 + t*(-0.060374 + t*(0.0017275 + t*(0.000651814 + t*0.00002373599))))
    elif y < 2050:
        t = y - 2000.0
        return 62.92 + t*(0.32217 + t*0.005589)
    elif y < 2150:
        u = (y - 1820.0)/100.0
        return -20.0 + 32.0*u*u - 0.5628*(2150.0 - y)
    else:
        u = (y - 1820.0)/100.0
        return -20.0 + 32.0*u*u
    return 0.0

def delta_t_table(year_start=0, year_end=4000, step=1):
    """Return list of [year, delta_t_seconds]."""
    return [[y, round(_delta_t_poly(float(y)), 2)] for y in range(year_start, year_end+1, step)]


# ---------------------------------------------------------------------------
# Binary file I/O (little-endian). Row schemas are defined in schema.py.
# ---------------------------------------------------------------------------
def write_rows(path, fmt, rows):
    st = struct.Struct("<" + fmt)
    with open(path, "wb") as f:
        for row in rows:
            f.write(st.pack(*row))

def write_rows_np(path, fmt, arr):
    st = struct.Struct("<" + fmt)
    with open(path, "wb") as f:
        for row in arr:
            f.write(st.pack(*[float(x) for x in row]))

# ---------------------------------------------------------------------------
# Calendar conversions (proleptic Gregorian) — for catalog dates
# ---------------------------------------------------------------------------
def jd_to_gregorian(jd):
    """JD (TDB, fractional) -> (year, month, day, fraction_of_day). Meeus."""
    jd = jd + 0.5
    Z = int(jd)
    F = jd - Z
    if Z < 2299161:
        A = Z
    else:
        alpha = int((Z - 1867216.25)/36524.25)
        A = Z + 1 + alpha - int(alpha/4)
    B = A + 1524
    C = int((B - 122.1)/365.25)
    D = int(365.25*C)
    E = int((B - D)/30.6001)
    day = B - D - int(30.6001*E)
    month = E - 1 if E < 14 else E - 13
    year = C - 4716 if month > 2 else C - 4715
    return year, month, day, F

def gregorian_to_jd(year, month, day, frac=0.0):
    """Proleptic Gregorian -> JD (Meeus)."""
    if month <= 2:
        year -= 1
        month += 12
    A = year // 100
    B = 2 - A + A // 4
    jd = int(365.25*(year + 4716)) + int(30.6001*(month + 1)) + day + B - 1524.5
    return jd + frac

def jd_to_iso(jd):
    y, m, d, f = jd_to_gregorian(jd)
    hh = int(f*24)
    mm = int((f*24 - hh)*60)
    ss = int(((f*24 - hh)*60 - mm)*60 + 0.5)
    if ss == 60:
        ss = 0; mm += 1
    if mm == 60:
        mm = 0; hh += 1
    if hh == 24:
        hh = 0; d += 1
    # handle month/day overflow crudely (rare at the month boundary)
    return "%04d-%02d-%02dT%02d:%02d:%02d" % (y, m, d, hh, mm, ss)
