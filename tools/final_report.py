"""
final_report.py — produce a human-readable summary of the full dataset.

Run after the full de441 pipeline completes:
  .setup/py tools/final_report.py

Reads data/index.json and prints stats useful for validating the result.
"""

from __future__ import annotations
import json, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def main():
    d = "data"
    with open(os.path.join(d, "index.json")) as f:
        idx = json.load(f)
    ecl = idx["files"]["eclipses"]
    eclipses = ecl["eclipses"]

    total = len(eclipses)
    by_type = {}
    for c in eclipses:
        by_type[c["type"]] = by_type.get(c["type"], 0) + 1

    jds = [c["jd_greatest"] for c in eclipses]
    span_yr = (max(jds) - min(jds)) / 365.2425
    rate = total / span_yr

    print("=" * 60)
    print("FULL ECLIPSE DATASET REPORT")
    print("=" * 60)
    print("ephemeris:", idx["meta"])
    print("total eclipses:", total)
    print("span (yr): %.1f" % span_yr)
    print("rate: %.3f / yr  (NASA: ~2.38)" % rate)
    print("by type:", by_type)
    print()
    print("first eclipse:", eclipses[0]["date"], eclipses[0]["type"])
    print("last  eclipse:", eclipses[-1]["date"], eclipses[-1]["type"])
    print()
    print("magnitude range:", min(c["magnitude"] for c in eclipses),
          "..", max(c["magnitude"] for c in eclipses))
    print("gamma range:", min(c["gamma"] for c in eclipses),
          "..", max(c["gamma"] for c in eclipses))

    # Per-century breakdown (spot check evenness)
    print()
    print("per-century counts (first 10 and last 5):")
    centuries = {}
    for c in eclipses:
        y = int(c["date"][:4]) // 100
        centuries[y] = centuries.get(y, 0) + 1
    keys = sorted(centuries)
    for k in keys[:10] + keys[-5:]:
        print("  century %3d: %d" % (k * 100, centuries[k]))
    print("  centuries with eclipses:", len(centuries))


if __name__ == "__main__":
    main()
