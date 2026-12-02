"""Ice forest seed-quadrant bias chi-square probe.

Measures whether rendered ice trees are uniformly distributed across the
four map quadrants, weighting the uniform null by per-quadrant LAND area
(snow/path/tree cells — i.e. cells eligible to host forest), not raw
quadrant area. A significant deviation indicates the forest seed
selection in PatchAndGrow / TreeScore is biased toward one half of the
map (e.g. seed 7012 top-half-empty residual after the patch-shape fix
shipped in [[ice_forest_render_ratio]]).

What is actually measured
-------------------------
Patch SEED positions are not exposed in the .mapgen.json sidecar (only
counts on context.forest.patches.seeds). So the probe uses RENDERED tree
mass from the .map file as a proxy for patch placement. This answers the
user's actual question ("is the top half empty?") because the residual
is a mass question; it is NOT a count of seeds, so the chi-square has
lower effective df than a seed-count test would. The decision rule below
holds for the mass question.

Null
----
For a map with T total rendered tree cells and per-quadrant land cells
L_q (q in {TL, TR, BL, BR}):  expected_q = T * L_q / sum(L_q).
chi^2 has 3 degrees of freedom. p via Wilson-Hilferty (stdlib).

Decision rule (per-style, n>=10 seeds)
--------------------------------------
  median p < 0.05 → BIAS_REAL — fix warranted (TreeScore weight rebalance / seed-jitter raise)
  median p > 0.10 → NOISE — do NOT touch PatchAndGrow / TreeScore
  0.05 ≤ median ≤ 0.10 → INCONCLUSIVE — bigger batch needed

Usage:
  python Tools/Probes/IceForestSeedQuadrantBias.py <dir-of-maps>
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections import defaultdict
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def _chi2_sf(x: float, df: int) -> float:
    """Wilson-Hilferty cube-root normal approximation. Good to ~3 sig figs in
    the tail we care about (df=3, x in 5..50)."""
    if x <= 0:
        return 1.0
    a = (x / df) ** (1.0 / 3.0)
    b = 1.0 - (2.0 / (9.0 * df))
    c = math.sqrt(2.0 / (9.0 * df))
    z = (a - b) / c
    # standard normal sf via erfc
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def _quadrant_counts(world):
    """Returns (trees_by_q, land_by_q). Quadrants split at floor(W/2)/floor(H/2).
    LAND = snow + path + tree (cells eligible for forest after IsExcluded
    rejects water/bank/cliff). cliff/water/structure cells are excluded
    from the null because PatchAndGrow already rejects them.
    """
    cls = build_visual_classifier(world["prefix"], "sub0")
    W, H = world["width"], world["height"]
    mx = W // 2
    my = H // 2
    trees = {"TL": 0, "TR": 0, "BL": 0, "BR": 0}
    land = {"TL": 0, "TR": 0, "BL": 0, "BR": 0}
    for y in range(H):
        ykey = "T" if y < my else "B"
        for x in range(W):
            xkey = "L" if x < mx else "R"
            qk = ykey + xkey
            tid = world["tiles"][y][x] & 0x1FF
            klass = cls(tid)
            # 'land' from build_visual_classifier groups snow + path + ice
            # together. 'tree' is its own class. Both contribute to the
            # null denominator (a tree cell COULD have been bare land too).
            if klass == "tree":
                trees[qk] += 1
                land[qk] += 1
            elif klass == "land":
                land[qk] += 1
    return trees, land


def _chi_square(trees, land):
    """Returns (chi2, p, expected) under H0: trees fall in proportion to
    land. Returns (None, None, None) if T<5 or any expected_q<1 (small-cell
    rule)."""
    T = sum(trees.values())
    L = sum(land.values())
    if T < 5 or L <= 0:
        return None, None, None
    expected = {q: T * land[q] / L for q in trees}
    if any(e < 1.0 for e in expected.values()):
        return None, None, expected
    chi2 = 0.0
    for q in trees:
        e = expected[q]
        chi2 += (trees[q] - e) ** 2 / e
    p = _chi2_sf(chi2, df=3)
    return chi2, p, expected


def _fmt_q(d):
    return "TL=%d TR=%d BL=%d BR=%d" % (d["TL"], d["TR"], d["BL"], d["BR"])


def _verdict(med_p: float, n: int) -> str:
    if n < 10:
        return "TOO_FEW_SAMPLES (need n>=30 for confident verdict)"
    if med_p < 0.05:
        return "BIAS_REAL (median p<0.05)"
    if med_p > 0.10:
        return "NOISE (median p>0.10) - do not change PatchAndGrow / TreeScore"
    return "INCONCLUSIVE (0.05<=p<=0.10) - larger batch needed"


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "StyleAuditAB")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    by_style = defaultdict(list)
    rows = []
    skipped_low_T = 0

    for mp in sorted(target.glob("grammar_ice_*.map")):
        meta_p = mp.parent / (mp.stem + ".mapgen.json")
        try:
            meta = json.load(open(meta_p, encoding="utf-8-sig"))
        except Exception:
            continue
        ctx = meta.get("context", {}) or {}
        try:
            style = ctx["grammarPlan"]["intent"]["iceLayout"].get("name", "?")
        except Exception:
            style = "?"
        m = re.search(r"_(\d+)\.map", mp.name)
        seed = m.group(1) if m else mp.stem

        try:
            world = load_map(mp)
        except Exception:
            continue
        if not world or world.get("prefix") != "ice":
            continue

        trees, land = _quadrant_counts(world)
        chi2, p, expected = _chi_square(trees, land)
        if p is None:
            skipped_low_T += 1
            continue
        T = sum(trees.values())
        max_q = max(trees, key=trees.get)
        min_q = min(trees, key=trees.get)
        rec = {
            "seed": seed,
            "style": style,
            "T": T,
            "trees": trees,
            "land": land,
            "chi2": chi2,
            "p": p,
            "max_q": max_q,
            "min_q": min_q,
        }
        rows.append(rec)
        by_style[style].append(rec)

    print(f"audit dir: {target}")
    print(f"ice maps with T>=5 trees and chi-square computed: {len(rows)}")
    print(f"skipped (T<5 or expected<1): {skipped_low_T}")
    print()
    if not rows:
        print("no data")
        sys.exit(0)

    print("--- per-map (sorted by p ascending — most-biased first) ---")
    print(f'  {"seed":>5}  {"style":>20}  {"T":>4}  {"chi2":>7}  {"p":>10}  bias  {"trees":<32}')
    for r in sorted(rows, key=lambda x: x["p"]):
        bias = f"{r['max_q']}>{r['min_q']}"
        print(f'  {r["seed"]:>5}  {r["style"]:>20}  {r["T"]:>4}  {r["chi2"]:>7.2f}  {r["p"]:>10.3e}  {bias:>5}  {_fmt_q(r["trees"])}')
    print()

    print("--- per-style aggregate ---")
    print(f'  {"style":>20}  {"n":>3}  {"med p":>9}  {"frac<.05":>9}  {"frac<.10":>9}  verdict')
    for style, recs in sorted(by_style.items(), key=lambda kv: -len(kv[1])):
        ps = [r["p"] for r in recs]
        med = median(ps)
        f05 = sum(1 for p in ps if p < 0.05) / len(ps)
        f10 = sum(1 for p in ps if p < 0.10) / len(ps)
        print(f'  {style:>20}  {len(recs):>3}  {med:>9.3e}  {f05:>9.2f}  {f10:>9.2f}  {_verdict(med, len(recs))}')
    print()

    ps = [r["p"] for r in rows]
    med = median(ps)
    print(f"--- pooled all-ice ({len(rows)} maps) ---")
    print(f"  median p = {med:.3e}")
    print(f"  frac p<0.05 = {sum(1 for p in ps if p < 0.05) / len(ps):.2f}")
    print(f"  frac p<0.10 = {sum(1 for p in ps if p < 0.10) / len(ps):.2f}")
    print(f"  pooled verdict: {_verdict(med, len(rows))}")


if __name__ == "__main__":
    main()
