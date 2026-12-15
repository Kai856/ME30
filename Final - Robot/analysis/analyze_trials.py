"""
Analyze load cell trials recorded from the robot control page.

    python analyze_trials.py                      # download from the Pi, then analyze
    python analyze_trials.py trials.csv           # analyze a saved file
    python analyze_trials.py http://<ip>:8000/trials.csv

Prints a calibration (in the KB2040's own model, ready to paste as SAVED_CAL),
the error of every trial, repeatability, a weight-category check and motor noise.
Saves a 3-panel plot next to the CSV: <name>_report.png
"""
import csv
import os
import statistics
import sys
import urllib.request

import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

DEFAULT_URL = "http://10.243.86.182:8000/trials.csv"
HERE = os.path.dirname(os.path.abspath(__file__))
CATEGORIES_G = [400, 700, 1000]          # per-robot share of the 0.8 / 1.4 / 2 kg payloads
THRESHOLDS_G = [(a + b) / 2 for a, b in zip(CATEGORIES_G, CATEGORIES_G[1:])]   # 550, 850
QUAD_IMPROVEMENT = 0.7                   # same rule as the KB2040's 'f' command
OUTLIER_MIN_G = 25                       # never call a trial an outlier for less than this
OUTLIER_SIGMAS = 4                       # ...or for less than 4x the typical error


def load(src):
    if src.startswith("http"):
        dest = os.path.join(HERE, "trials.csv")
        print(f"downloading {src} -> {dest}")
        with urllib.request.urlopen(src, timeout=10) as r, open(dest, "wb") as f:
            f.write(r.read())
        src = dest
    with open(src, newline="") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        for k in ("ref_g", "mean_raw", "sd_raw", "mean_filt", "sd_filt", "drive_max_pct", "lift_max_pct"):
            r[k] = float(r[k])
        r["moving"] = r["drive_max_pct"] > 0 or r["lift_max_pct"] > 0
    return src, rows


def responds_to_weight(still, units):
    """Refuse to calibrate when the reading does not actually follow the weight."""
    x = np.array([r["mean_filt"] for r in still])
    y = np.array([r["ref_g"] for r in still])
    if np.ptp(y) <= 0:
        print("! all trials used the same reference weight: record several different weights")
        return False
    # robust to a few bad rows: fit the median reading at each weight, median-based scatter
    refs = np.array(sorted(set(y)))
    med = np.array([np.median(x[y == g]) for g in refs])
    slope, icpt = np.polyfit(refs, med, 1)                  # reading units per gram
    resid = x - (slope * y + icpt)
    scatter = max(1.4826 * float(np.median(np.abs(resid - np.median(resid)))), 1e-9)
    span = abs(slope) * np.ptp(y)                          # change across the tested range
    print(f"sensitivity: {slope * 1000:+.3f} {units} per kg, typical scatter {scatter:.2f} {units}")
    print("  reading by reference weight:")
    for g in sorted(set(y)):
        v = x[y == g]
        print(f"    {g:6.0f} g: {v.mean():8.2f} {units}  (range {v.min():.2f} .. {v.max():.2f}, {len(v)} trials)")
    if span < 10 * scatter:
        print(f"\n!! The reading does not follow the weight: {np.ptp(y):.0f} g of change moves it only "
              f"{span:.2f} {units}, against {scatter:.2f} {units} of scatter.")
        print("!! No calibration is possible from this data, so no SAVED_CAL is printed. Check that the load")
        print("!! reaches the cell and the signal reaches the KB2040 (see README troubleshooting), then record again.")
        return False
    return True


def fit_calibration(still, units):
    """Returns (to_g, grams per reading unit, printable summary lines)."""
    x = np.array([r["mean_filt"] for r in still])
    y = np.array([r["ref_g"] for r in still])
    out = []
    if units == "mV":
        # KB2040 model: grams = a*dV + b*dV^2, dV in volts, zero at tare
        xv = x / 1000.0
        lin = np.linalg.lstsq(xv[:, None], y, rcond=None)[0]
        cal, name = (float(lin[0]), 0.0), "linear"
        rms_lin = float(np.sqrt(np.mean((lin[0] * xv - y) ** 2)))
        if len(set(np.round(y))) >= 3:
            quad = np.linalg.lstsq(np.column_stack([xv, xv ** 2]), y, rcond=None)[0]
            rms_quad = float(np.sqrt(np.mean((quad[0] * xv + quad[1] * xv ** 2 - y) ** 2)))
            out.append(f"fit rms error: linear {rms_lin:.1f} g, quadratic {rms_quad:.1f} g")
            if rms_quad < QUAD_IMPROVEMENT * rms_lin:
                cal, name = (float(quad[0]), float(quad[1])), "quadratic"
        else:
            out.append(f"fit rms error: linear {rms_lin:.1f} g (use 3+ different weights to test a curve)")
        out.append(f"using {name} fit  ->  paste into kb2040/code.py:")
        out.append(f"    SAVED_CAL = ({cal[0]:.4f}, {cal[1]:.4f})")

        def to_g(v):
            v = np.asarray(v, dtype=float) / 1000.0
            return cal[0] * v + cal[1] * v * v
        return to_g, cal[0] / 1000.0, out
    # KB2040 already reports grams: check it, and fit a straight-line correction
    b, a = np.polyfit(x, y, 1)
    raw_err = x - y
    out.append(f"KB2040 grams as-is: mean error {raw_err.mean():+.1f} g, rms {np.sqrt(np.mean(raw_err ** 2)):.1f} g")
    out.append(f"best correction: true = {a:+.2f} + {b:.4f} * reading")
    return (lambda v: a + b * np.asarray(v, dtype=float)), b, out


def category(g):
    return sum(g > t for t in THRESHOLDS_G)   # 0, 1, 2 -> 400, 700, 1000 g


def condition(r):
    if r["note"]:
        return r["note"]
    if r["drive_max_pct"] or r["lift_max_pct"]:
        return f"drive {r['drive_max_pct']:.0f}% lift {r['lift_max_pct']:.0f}%"
    return "motors off"


def main():
    src, rows = load(sys.argv[1] if len(sys.argv) > 1 else DEFAULT_URL)
    if not rows:
        sys.exit("no trials yet - record some on the control page first")
    units = statistics.mode(r["units"] for r in rows)
    mixed = [r["trial"] for r in rows if r["units"] != units]
    if mixed:
        print(f"! ignoring trials {', '.join(mixed)}: recorded in a different unit than {units}")
    rows = [r for r in rows if r["units"] == units]
    still = [r for r in rows if not r["moving"]]
    if len(still) < 2:
        sys.exit("need at least 2 trials with the motors off to fit a calibration")

    print(f"\n{len(rows)} trials ({len(still)} with motors off), readings in {units}")
    if not responds_to_weight(still, units):
        sys.exit(1)

    # ---- calibration (fit, drop obvious outliers such as typos, refit) -----
    to_g, slope_g_per_unit, summary = fit_calibration(still, units)
    err = to_g([r["mean_filt"] for r in still]) - np.array([r["ref_g"] for r in still])
    sigma = 1.4826 * float(np.median(np.abs(err - np.median(err))))   # robust spread
    limit = max(OUTLIER_MIN_G, OUTLIER_SIGMAS * sigma)
    outliers = [r for r, e in zip(still, err) if abs(e) > limit]
    if outliers and len(still) - len(outliers) >= 2:
        print(f"! excluded {len(outliers)} outlier trial(s), more than {limit:.0f} g off the fit "
              "(typo in the reference? scale not settled?):")
        for r, e in zip(still, err):
            if abs(e) > limit:
                print(f"    trial {r['trial']}: ref {r['ref_g']:.0f} g, reading {r['mean_filt']:.1f} {units} ({e:+.0f} g off)")
        still = [r for r in still if r not in outliers]
        to_g, slope_g_per_unit, summary = fit_calibration(still, units)
    print("\n".join(summary))
    x = np.array([r["mean_filt"] for r in still])
    y = np.array([r["ref_g"] for r in still])

    # ---- accuracy --------------------------------------------------------
    pred = to_g(x)
    err = pred - y
    print(f"\naccuracy (motors off): rms {np.sqrt(np.mean(err ** 2)):.1f} g, worst {np.abs(err).max():.1f} g")
    print("  trial   ref g   measured g   error")
    for r, p, e in sorted(zip(still, pred, err), key=lambda t: t[0]["ref_g"]):
        print(f"  {r['trial']:>5} {r['ref_g']:7.0f} {p:12.1f} {e:+8.1f}")

    groups = {}
    for r, p in zip(still, pred):
        groups.setdefault(round(r["ref_g"]), []).append(float(p))
    rep = {g: statistics.pstdev(v) for g, v in groups.items() if len(v) >= 2}
    if rep:
        print("\nrepeatability (same reference, several trials):")
        for g in sorted(rep):
            print(f"  {g:5d} g: spread (sd) {rep[g]:.1f} g over {len(groups[g])} trials")

    # ---- weight categories ----------------------------------------------
    wrong = [(r, p) for r, p in zip(still, pred) if category(p) != category(r["ref_g"])]
    print(f"\ncategory check (thresholds {THRESHOLDS_G[0]:.0f} g / {THRESHOLDS_G[1]:.0f} g): "
          f"{len(still) - len(wrong)}/{len(still)} trials land in the right category")
    for r, p in wrong:
        print(f"  ! trial {r['trial']}: ref {r['ref_g']:.0f} g read as {p:.0f} g")
    margin = min(abs(c - t) for c in CATEGORIES_G for t in THRESHOLDS_G)
    print(f"  (each category is {margin:.0f} g from the nearest threshold, so errors under ~{margin:.0f} g are safe)")

    # ---- noise by condition ----------------------------------------------
    noise = {}
    for r in rows:
        noise.setdefault(condition(r), []).append(r["sd_raw"] * abs(slope_g_per_unit))
    print("\nnoise during a trial (raw readings, sd in grams):")
    for c, v in sorted(noise.items(), key=lambda kv: statistics.fmean(kv[1])):
        print(f"  {c:28s} {statistics.fmean(v):6.1f} g   ({len(v)} trials)")

    # ---- plot -------------------------------------------------------------
    fig, ax = plt.subplots(1, 3, figsize=(16, 4.8))
    mv = [r for r in rows if r["moving"]]
    ax[0].scatter(y, x, label="motors off", zorder=3)
    if mv:
        ax[0].scatter([r["ref_g"] for r in mv], [r["mean_filt"] for r in mv], marker="x", color="C3", label="motor running")
    gx = np.linspace(min(x.min(), 0), x.max() * 1.05, 200)
    ax[0].plot(to_g(gx), gx, color="C1", label="calibration fit")
    ax[0].set(xlabel="reference weight (g)", ylabel=f"load cell reading ({units})", title="Reading vs reference")
    ax[0].legend()
    ax[1].axhline(0, color="#888", lw=1)
    ax[1].scatter(y, err, zorder=3)
    for t in THRESHOLDS_G:
        ax[1].axvline(t, color="#c62828", ls=":", lw=1)
    ax[1].set(xlabel="reference weight (g)", ylabel="error (g)", title="Error with fitted calibration (motors off)")
    names = sorted(noise, key=lambda c: statistics.fmean(noise[c]))
    ax[2].barh(names, [statistics.fmean(noise[c]) for c in names], color="C0")
    ax[2].set(xlabel="noise: sd of raw readings (g)", title="Noise by condition")
    fig.tight_layout()
    out = os.path.splitext(src)[0] + "_report.png"
    fig.savefig(out, dpi=120)
    print(f"\nplot saved: {out}")


if __name__ == "__main__":
    main()
