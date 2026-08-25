"""
build_index.py — produce the final data/index.json the React frontend loads.

index.json is the single entry point: it points at meta.json, eclipses.json,
windows.bin (+ per-eclipse offsets), and the element files, so the frontend
can lazy-load only what it needs (via HTTP Range for the binary files).

Reads:
  data/eclipses.json
  data/windows_index.json   (from build_windows.py)
Writes:
  data/index.json
"""

from __future__ import annotations
import argparse, json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="data")
    args = ap.parse_args()

    d = args.dir
    with open(os.path.join(d, "eclipses.json")) as f:
        ecl = json.load(f)
    with open(os.path.join(d, "windows_index.json")) as f:
        wind = json.load(f)
    with open(os.path.join(d, "meta.json")) as f:
        meta = json.load(f)

    # Map eclipse id -> window slice
    window_by_id = {w["id"]: w for w in wind["windows"]}
    for c in ecl["eclipses"]:
        c["window"] = window_by_id.get(c["id"])

    index = {
        "meta": os.path.join(d, "meta.json"),
        "eclipses": os.path.join(d, "eclipses.json"),
        "windows": os.path.join(d, "windows.bin"),
        "elements_earth": os.path.join(d, "elements_earth.bin"),
        "elements_moon": os.path.join(d, "elements_moon.bin"),
        "eclipse_count": len(ecl["eclipses"]),
        "files": {
            "meta": meta,
            "eclipses": ecl,
            "windows_index": wind,
        },
    }
    with open(os.path.join(d, "index.json"), "w") as f:
        json.dump(index, f, indent=1)
    print("Wrote", os.path.join(d, "index.json"))
    print("  eclipses:", len(ecl["eclipses"]))
    print("  windows:", len(wind["windows"]))


if __name__ == "__main__":
    main()
