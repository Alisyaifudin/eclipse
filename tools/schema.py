"""
schema.py — data file formats for the eclipse dataset.

Output files (all little-endian binary unless noted):
  data/meta.json          — constants the frontend needs (radii, GM, ERA, delta-T)
  data/eclipses.json      — index of every eclipse: id, type, magnitude, gamma,
                            window byte-offset/length in windows.bin
  data/windows.bin        — dense Sun/Moon (geocentric) positions at 1-min steps
                            around each eclipse
  data/elements_earth.bin — Earth's osculating orbit (around Sun), monthly
  data/elements_moon.bin  — Moon's osculating orbit (around Earth), weekly

Row layouts (struct format strings, little-endian '<' implied):
  WINDOW_ROW   = "d ddd ddd"          # jd, sun xyz (AU), moon xyz (AU)   = 56 B
  ELEM_ROW     = "d ddddd ddddd"      # jd, a e i O w, (nu)               = 96 B
"""

from __future__ import annotations
import json, math, os, datetime as _dt

# --- Row schemas ------------------------------------------------------------
WINDOW_FMT = "d3d3d"      # jd + sun[3] + moon[3] (56 bytes)
WINDOW_SIZE = 56
ELEM_FMT   = "d6d"        # jd + a,e,i,O,omega,nu (56 bytes)  -- note: we keep 6
ELEM_SIZE  = 56

# Column names for elements rows (jd, a, e, i, Omega, omega, nu)
ELEM_COLS = ["jd", "a", "e", "i", "Omega", "omega", "nu"]

# --- meta.json ----------------------------------------------------------------
def build_meta(ephem_file, jd_start, jd_end, n_eclipses,
               earth_rows, moon_rows, window_count, window_bytes,
               delta_t, sampling):
    """Assemble the meta.json dict."""
    import common
    meta = {
        "name": "solar-eclipse-dataset-v1",
        "ephemeris": os.path.basename(ephem_file),
        "frames": "barycentric J2000 ecliptic",
        "units": {
            "distance": "AU", "time": "JD (TDB)", "angles": "deg",
            "radius": "km", "delta_t": "seconds"
        },
        "jd_range": [round(jd_start, 6), round(jd_end, 6)],
        "bodies": {
            "sun":  {"radius_km": common.R_SUN_KM},
            "moon": {"radius_km": common.R_MOON_KM},
            "earth": {
                "r_eq_km": common.R_EARTH_EQ_KM,
                "r_pol_km": common.R_EARTH_POL_KM,
                "flattening": round(common.EARTH_FLATTENING, 7)
            }
        },
        "gm_au3_day2": {
            "sun": common.GM_SUN_AU3_DAY2,
            "earth": common.GM_EARTH_AU3_DAY2,
            "moon": common.GM_MOON_AU3_DAY2
        },
        "earth_rotation": {
            "era_c0": common.ERA_C0,
            "era_c1": common.ERA_C1,
            "ref_jd": common.JD_J2000,
            "note": "ERA_rad = 2*pi*(c0 + c1*(jd_ut1 - ref_jd)) mod 2pi"
        },
        "sampling": sampling,
        "counts": {
            "eclipses": n_eclipses,
            "earth_element_rows": earth_rows,
            "moon_element_rows": moon_rows,
            "window_rows": window_count,
            "window_bytes": window_bytes
        },
        "delta_t": {
            "note": "TT - UT1 in seconds; Espenak-Meeus polynomial, yearly",
            "table": delta_t,
        },
        "generated_at": _dt.datetime.now(_dt.timezone.utc).isoformat()
    }
    return meta

def write_meta(path, meta):
    with open(path, "w") as f:
        json.dump(meta, f, indent=2)

def read_meta(path):
    with open(path) as f:
        return json.load(f)

# --- windows.bin -------------------------------------------------------------
def write_windows(path, jds, sun_pos, moon_pos):
    """jds: (n,) JD array; sun_pos, moon_pos: (n,3) AU geocentric arrays."""
    import struct
    st = struct.Struct("<" + WINDOW_FMT)
    n = len(jds)
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"WIN1", 1, n))   # magic, version, count
        for i in range(n):
            f.write(st.pack(float(jds[i]),
                            *[float(x) for x in sun_pos[i]],
                            *[float(x) for x in moon_pos[i]]))
    return 12 + n * WINDOW_SIZE   # bytes written

def read_windows(path, start_row=0, count=None):
    """Read rows from windows.bin. Returns (jds, sun, moon) or None."""
    import struct
    with open(path, "rb") as f:
        magic, ver, n = struct.unpack("<4sII", f.read(12))
        if magic != b"WIN1":
            raise ValueError(f"bad magic {magic}")
        st = struct.Struct("<" + WINDOW_FMT)
        f.seek(12 + start_row * WINDOW_SIZE)
        nread = count if count is not None else n - start_row
        jds = []; sun = []; moon = []
        for _ in range(nread):
            row = st.unpack(f.read(WINDOW_SIZE))
            jds.append(row[0])
            sun.append(row[1:4])
            moon.append(row[4:7])
    import numpy as np
    return (np.array(jds), np.array(sun), np.array(moon))

def window_offset_for(jd_greatest, windows_meta):
    """Look up byte offset/count for an eclipse by scanning windows_meta."""
    for w in windows_meta:
        if abs(w["jd"] - jd_greatest) < 0.5:
            return w
    return None

# --- elements_*.bin ----------------------------------------------------------
def write_elements(path, jds, elems_dict, cols=ELEM_COLS):
    """elems_dict: dict of arrays keyed by column name (a,e,i,Omega,omega,nu)."""
    import struct
    n = len(jds)
    st = struct.Struct("<" + ELEM_FMT)   # jd + 6 doubles
    with open(path, "wb") as f:
        f.write(struct.pack("<4sII", b"ELM1", 1, n))
        for i in range(n):
            row = [float(jds[i])]
            for c in cols[1:]:
                row.append(float(elems_dict[c][i]))
            f.write(st.pack(*row))
    return 12 + n * ELEM_SIZE

def read_elements(path, start_row=0, count=None):
    import struct
    with open(path, "rb") as f:
        magic, ver, n = struct.unpack("<4sII", f.read(12))
        if magic != b"ELM1":
            raise ValueError(f"bad magic {magic}")
        st = struct.Struct("<" + ELEM_FMT)
        f.seek(12 + start_row * ELEM_SIZE)
        nread = count if count is not None else n - start_row
        rows = []
        for _ in range(nread):
            rows.append(st.unpack(f.read(ELEM_SIZE)))
    import numpy as np
    arr = np.array(rows)
    return arr  # (n,7): jd,a,e,i,Omega,omega,nu
