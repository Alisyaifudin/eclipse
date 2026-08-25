# Eclipse Dataset — File Reference

This document describes every file produced by the v1 pipeline (pure JPL DE441
ephemeris, no N-body simulation), its exact shape, and how a React frontend
should read it.

**Dataset summary**: 9,474 solar eclipses spanning year 0–4000 CE, detected at
2.37 eclipses/year (NASA: 2.38). Types: 3,085 partial / 3,715 annular / 2,674
total. Validated against 6 known NASA eclipses (all match in date + type).

---

## 1. index.json — entry point (6.4 MB)

**This is the file the frontend fetches first.** It points at everything else.

```jsonc
{
  "meta": "data/meta.json",                    // path to constants file
  "eclipses": "data/eclipses.json",            // path to eclipse list
  "windows": "data/windows.bin",               // path to dense position windows
  "elements_earth": "data/elements_earth.bin", // path to Earth orbit elements
  "elements_moon": "data/elements_moon.bin",   // path to Moon orbit elements
  "eclipse_count": 9474,
  "files": {                                    // embedded copies (bloat - see note)
    "meta": { ... },                            // same content as meta.json
    "eclipses": { "eclipses": [ ...9474 items... ] },
    "windows_index": { "count": 9474, "windows": [ ...9474 items... ] }
  }
}
```

**Access pattern**: fetch once, read the files.eclipses.eclipses array for the
master list, and use eclipse.window (embedded per-eclipse) for the byte
offsets into windows.bin.

> **Note**: files duplicates eclipses.json + windows_index.json inline, which
> is why this file is 6.4 MB. The frontend can either use the inline copies and
> skip the two separate files, or (better) read only the top-level
> eclipse_count + paths and fetch eclipses.json separately. A future build can
> slim this file to ~10 KB by dropping the files blob.

---

## 2. eclipses.json — master eclipse list (1.9 MB)

Plain JSON, one object per eclipse:

```jsonc
{
  "eclipses": [
    {
      "id": 1,                          // 1-based, stable across the dataset
      "type": "partial",                // "total" | "annular" | "partial"
      "jd_greatest": 1721229.073985,    // JD (TDB) of greatest eclipse
      "date": "0000-06-20T13:46:32",    // ISO8601, proleptic Gregorian
      "gamma": 1.0872,                  // shadow-axis offset from Earth center, in R_earth
      "magnitude": 0.8611,              // fraction of Sun's diameter covered at max
      "lat_moon": 1.3449,               // Moon's ecliptic latitude at new moon (deg)
      "umbra_km": 101.6,                // umbra radius at Earth's distance (km; <0 = annular)
      "window": {                        // only present when read through index.json
        "id": 1,
        "jd": 1721229.073985,           // same as jd_greatest
        "start_jd": 1721229.021902,     // window start (greatest - ~1.25 h)
        "end_jd": 1721229.126068,       // window end   (greatest + ~1.25 h)
        "step_min": 1.0,                // sampling step in minutes
        "count": 151,                   // number of rows in this window
        "byte_offset": 12,              // byte offset of window's first row in windows.bin
        "byte_length": 8456             // bytes occupied (count * 56)
      }
    }
    // ... 9,474 total
  ]
}
```

**Access pattern**: the list view, the timeline markers, "jump to eclipse".
To render an eclipse's path, fetch windows.bin starting at window.byte_offset
for window.byte_length bytes (HTTP Range), parse 56-byte rows, and derive
geometry (see section 5).

---

## 3. windows.bin — dense Sun/Moon positions around each eclipse (77 MB)

Binary, little-endian. One stream of rows, concatenated eclipse-by-eclipse.

**Header** (12 bytes):
```
offset  size  type    field
0       4     char[4] magic = "WIN1"
4       4     uint32  version = 1
8       4     uint32  row_count = 1430574
```

**Rows** (56 bytes each, starting at byte offset 12), repeated row_count times:
```
offset  size  type    field            units
0       8     float64 jd               JD (TDB)
8       8     float64 sun_x            AU
16      8     float64 sun_y            AU
24      8     float64 sun_z            AU
32      8     float64 moon_x           AU
40      8     float64 moon_y           AU
48      8     float64 moon_z           AU
```

**Frame**: Sun and Moon are **geocentric** (relative to Earth's center), in the
**barycentric J2000 ecliptic** frame (SPK ICRF rotated to ecliptic). Earth is at
the origin — its position is implied (0,0,0).

**Access pattern** (the important one):
1. From eclipses.json / index.json, read the eclipse's window block.
2. Issue an HTTP Range request on windows.bin for bytes
   byte_offset .. byte_offset+byte_length-1 — fetch only the ~8.5 KB slice for
   that eclipse, not the 77 MB file.
3. Parse 56-byte rows: jd, sun[3], moon[3].
4. **Derive the path in the frontend** (Besselian-style): shadow axis = line
   through Sun and Moon positions; intersect the umbra/penumbra cone (radii
   from meta.json body radii + distances) with the rotating oblate Earth (ERA
   from meta.json) -> ground track lat/lon per minute, contact times, duration.
   The 1-minute sampling over +/-1.25 h is enough for second-level event timing
   via interpolation.

**Example slice for eclipse #1**: offset 12, 151 rows, JD 1721229.0219 ->
1721229.1261.

---

## 4. elements_moon.bin / elements_earth.bin — osculating orbital elements

Binary, little-endian. **Moon**: weekly samples (208,763 rows). **Earth**:
monthly samples (48,700 rows).

**Header** (12 bytes):
```
offset  size  type    field
0       4     char[4] magic = "ELM1"
4       4     uint32  version = 1
8       4     uint32  row_count
```

**Rows** (56 bytes each, starting at offset 12):
```
offset  size  type    field    units
0       8     float64 jd       JD (TDB)
8       8     float64 a        semi-major axis, AU
16      8     float64 e        eccentricity
24      8     float64 i        inclination to ecliptic, deg
32      8     float64 Omega    longitude of ascending node, deg [0,360)
40      8     float64 omega    argument of periapsis, deg [0,360)
48      8     float64 nu       true anomaly, deg [0,360)
```

**Reference frame**:
- elements_earth.bin: Earth **around the Sun** (heliocentric), mu = GM_sun.
- elements_moon.bin: Moon **around Earth** (geocentric), mu = GM_earth.

Both in the **J2000 ecliptic** frame (SPK ICRF rotated to ecliptic).

**Critical detail — mean anomaly is NOT stored.** The frontend must reconstruct
it for animation:
```js
// n = mean motion (rad/day); M0 at reference time; t0 = row's jd
const n  = Math.sqrt(GM / (a*a*a));           // GM from meta.json (AU^3/day^2)
const M  = M0 + n * (jd - t0);                // wrap to [0, 2*pi)
const E  = solveKepler(M, e);                 // Newton iteration, ~5 steps
const nu = 2*Math.atan2(Math.sqrt(1+e)*Math.sin(E/2),
                        Math.sqrt(1-e)*Math.cos(E/2));  // true anomaly
// position from (a, e, nu) via standard conic formulas
```
This is why weekly sampling is enough for the Moon's 13 deg/day motion — only
the slow elements (a,e,i,Omega,omega) are sampled; M is computed exactly from
interpolated a.

**Access pattern**: orbit view / time slider. Interpolate a,e,i,Omega,omega
between rows (linear is fine for rendering; cubic for smoothness), reconstruct
M, solve Kepler, draw the Sun/Earth/Moon. Fetch the whole file (2.7 MB / 12 MB)
or Range-slice the years you need.

---

## 5. meta.json — constants (186 KB)

Constants the frontend needs to derive geometry and rotation.

```jsonc
{
  "name": "solar-eclipse-dataset-v1",
  "ephemeris": "de441.bsp",
  "frames": "barycentric J2000 ecliptic",
  "units": {
    "distance": "AU", "time": "JD (TDB)", "angles": "deg",
    "radius": "km", "delta_t": "seconds"
  },
  "jd_range": [1721057.5, 3182078.5],          // year 0 -> 4000
  "bodies": {
    "sun":   { "radius_km": 696000.0 },
    "moon":  { "radius_km": 1737.4 },
    "earth": { "r_eq_km": 6378.137, "r_pol_km": 6356.752, "flattening": 0.0033529 }
  },
  "gm_au3_day2": {
    "sun": 0.0002959122082855911,
    "earth": 8.887692446063294e-10,
    "moon": 1.093189390382222e-11
  },
  "earth_rotation": {
    "era_c0": 0.7790572732640,
    "era_c1": 1.00273781191135448,
    "ref_jd": 2451545.0,
    "note": "ERA_rad = 2*pi*(c0 + c1*(jd_ut1 - ref_jd)) mod 2pi"
  },
  "sampling": { "daily_step_days": 1.0 },
  "counts": {
    "eclipses": 9474, "earth_element_rows": 0,
    "moon_element_rows": 0, "window_rows": 0, "window_bytes": 0
  },
  "delta_t": {
    "note": "TT - UT1 in seconds; Espenak-Meeus polynomial, yearly",
    "table": [[0, 10583.6], [1, 10553.94], ...]  // 4001 entries: [year, deltaT sec]
  },
  "generated_at": "2026-08-25T05:04:32+00:00"
}
```

**Access pattern**: load once at app start. Use body radii for shadow-cone
geometry, gm for Kepler reconstruction, earth_rotation to spin the globe,
delta_t.table to convert TT->UT1 (or derive the longitude shift) when showing
local times on the ground.

> **Note**: counts.earth_element_rows/moon_element_rows/window_rows/
> window_bytes are currently **0** (a known gap - build_catalog.py writes
> placeholder zeros and the later stages don't update them). The real row
> counts are in the file headers (row_count at byte 8 of each .bin) and in
> index.json's files.windows_index. Treat counts as informational only.

---

## 6. windows_index.json — window offsets (1.9 MB)

**Redundant** with index.json's embedded copy. Same windows array (9,474
entries of {id, jd, start_jd, end_jd, step_min, count, byte_offset,
byte_length}). The frontend can use either this file or index.json; they are
identical. Not needed if you read index.json.

---

## 7. catalog_candidates.json — raw candidates (1.8 MB)

Debug/audit output from build_catalog.py before the gamma filter. Same shape
as eclipses.json entries (plus lat_moon/umbra_km), but **no** window field.
Not needed by the frontend.

---

## File-format cheat sheet

| File | Format | Row size | Rows | Access |
|---|---|---|---|---|
| index.json | JSON | - | 1 | fetch once |
| eclipses.json | JSON | - | 9,474 | fetch once |
| windows.bin | binary LE | 56 B | 1,430,574 | **HTTP Range per eclipse** |
| elements_moon.bin | binary LE | 56 B | 208,763 | fetch or Range |
| elements_earth.bin | binary LE | 56 B | 48,700 | fetch or Range |
| meta.json | JSON | - | 1 | fetch once |
| windows_index.json | JSON | - | 9,474 | redundant (use index.json) |

## Binary parsing snippet (JavaScript)

```js
// Parse a windows.bin slice: ArrayBuffer of byte_length bytes
function parseWindows(buf) {
  const dv = new DataView(buf);
  const rows = [];
  for (let off = 0; off + 56 <= buf.byteLength; off += 56) {
    rows.push({
      jd:      dv.getFloat64(off, true),
      sun:  [dv.getFloat64(off + 8,  true), dv.getFloat64(off + 16, true), dv.getFloat64(off + 24, true)],
      moon: [dv.getFloat64(off + 32, true), dv.getFloat64(off + 40, true), dv.getFloat64(off + 48, true)],
    });
  }
  return rows;
}
// Same layout (jd + 6 doubles) applies to elements_*.bin - rename the fields.

// Fetch one eclipse's dense window:
const w = eclipse.window;
const res = await fetch('windows.bin', {
  headers: { Range: 'bytes=' + w.byte_offset + '-' + (w.byte_offset + w.byte_length - 1) }
});
const buf = await res.arrayBuffer();
const rows = parseWindows(buf);   // 151 rows
```
