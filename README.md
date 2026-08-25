# Solar Eclipse Dataset (v1) — pure JPL ephemeris

Produces a static, minimal dataset of every solar eclipse from year 0 to 4000 CE
for a React frontend.  No N-body simulation — positions come straight from the
JPL DE441 ephemeris (the ground truth).  v2 (future) will cross-check with a
REBOUND+ASSIST integration.

## Data files (what the frontend loads)

| File | Contents | Size (full range) |
|---|---|---|
| `data/index.json` | entry point: paths + counts | ~KBs |
| `data/meta.json` | constants: radii, GM, Earth Rotation Angle, Delta-T table | ~KBs |
| `data/eclipses.json` | every eclipse: id, type, magnitude, gamma, date, window offset | ~1–2 MB |
| `data/windows.bin` | dense Sun/Moon (geocentric, AU) 1-min steps around each eclipse | ~100–160 MB |
| `data/elements_earth.bin` | Earth orbit elements (around Sun), monthly | ~2.7 MB |
| `data/elements_moon.bin` | Moon orbit elements (around Earth), weekly | ~11.7 MB |

## Conventions

- **Frame**: barycentric J2000 ecliptic (SPK ICRF rotated to ecliptic).
- **Units**: AU, JD (TDB), degrees.  Radii in km.
- **windows.bin** rows: `jd, sun_x, sun_y, sun_z, moon_x, moon_y, moon_z`
  (Sun/Moon **geocentric** — relative to Earth).
- **elements_*.bin** rows: `jd, a, e, i, Omega, omega, nu` (a in AU, angles deg).
  `nu` is true anomaly.  Mean anomaly `M` is NOT stored — the frontend
  reconstructs `M(t) = M0 + n*(t-t0)`, `n = sqrt(GM/a^3)`, and solves
  Kepler's equation (this is why weekly sampling suffices for the 13°/day Moon).

## Pipeline

```
data/ephem/de441.bsp  (JPL DE441, 3.15 GB — covers -13000..+17000 CE)
        |
        v
tools/build_catalog.py   daily scan -> new-moon near node -> eclipses.json
        |
        +---> tools/build_windows.py   1-min Sun/Moon around each -> windows.bin
        |
        +---> tools/build_elements.py  monthly Earth + weekly Moon -> elements_*.bin
        |
        v
tools/build_index.py  -> index.json
tools/verify.py       cross-check known eclipses
```

## Run

```bash
# de441 (full 0-4000) or de440 (1550-2650, dev)
curl -C - -o data/ephem/de441.bsp https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de441.bsp
curl -C - -o data/ephem/de440.bsp https://ssd.jpl.nasa.gov/ftp/eph/planets/bsp/de440.bsp

.setup/py tools/build_catalog.py --ephem data/ephem/de441.bsp --start 0 --end 4000 --out data/eclipses.json
.setup/py tools/build_windows.py --ephem data/ephem/de441.bsp --eclipses data/eclipses.json
.setup/py tools/build_elements.py --ephem data/ephem/de441.bsp --start 0 --end 4000
.setup/py tools/build_index.py --dir data
.setup/py tools/verify.py --eclipses data/eclipses.json
```

## Accuracy (validated against NASA 5-millennium canon)

| Known eclipse | Found | delta | type | mag (NASA) |
|---|---|---|---|---|
| 2017-08-21 | 2017-08-21T18:27 | 0.27 d | total | 1.03 |
| 2020-06-21 | 2020-06-21T06:41 | 0.22 d | annular | 0.99 |
| 2008-08-01 | 2008-08-01T10:22 | 0.07 d | total | 1.02 |

Dates are within hours (greatest eclipse vs. new-moon instant).  Types and
magnitudes within ~0.02.  Detection rate ~2.28/yr vs. NASA's 2.38/yr — the gap
is marginal near-limb partials at the visibility cutoff (gamma ~1.55).
