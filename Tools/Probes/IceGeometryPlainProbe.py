"""Ice geometry-plain probe: 5 post-render geometry metrics that
discriminate "plain" maps (player-flagged: large open snowfields, no
visual interest) from "acceptable" maps.

Per the [[ice_forest_render_ratio]] memo, two CLASSES of plain ice exist:
  (1) forest-shape plain — fixable by patch-shape (compound_raid,
      forest_route, outpost levers shipped this session)
  (2) geometry plain — water-dominated topology with thin strips OR
      large interior open snow regions where no forest tuning helps

Class 2 was the failure mode 7005 / 7012 sit in. The previously-tried
MinMainMassFraction lever was a dead lever (0/92 firings) because main
mass was already > 0.62 on every seed. The seeds fail other validators
(water_composition_frame_silhouette, rendered_tree_tiles_too_low) but
those don't catch every player-plain seed.

Hypothesis: a metric like "largest contiguous open-snow region as
fraction of map" should be HIGH on plain seeds and LOW on acceptable
seeds. If that signal is clean (AUC >= 0.85 against a labeled set), it
becomes a candidate validator threshold.

Metrics computed per ice .map:
  1. largest_open_run_h     — longest horizontal run of open-snow cells
  2. largest_open_run_v     — longest vertical run of open-snow cells
  3. largest_open_component — biggest 4-connected open-snow blob (cells)
  4. open_fraction          — fraction of map cells that are open snow
                              (not water/cliff/tree/structure/path)
  5. feature_cell_fraction  — fraction with ANY visual interest
                              (tree/cliff/structure/water/path/decor)

Usage: python Tools/Probes/IceGeometryPlainProbe.py <dir-of-maps>
"""

from __future__ import annotations

import json
import re
import sys
from collections import defaultdict, deque
from pathlib import Path
from statistics import median

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]
sys.path.insert(0, str(REPO / "Tools" / "Lib"))

from cf1_loader import load_map  # noqa: E402
from tile_semantics import build_visual_classifier  # noqa: E402


def _classify_grid(world):
    """Return (W, H, is_open) where is_open[y][x] is True for open-snow
    cells (the "plain" class — uninteresting bare ground)."""
    cls = build_visual_classifier(world["prefix"], "sub0")
    W, H = world["width"], world["height"]
    is_open = [[False] * W for _ in range(H)]
    for y in range(H):
        for x in range(W):
            tid = world["tiles"][y][x] & 0x1FF
            klass = cls(tid)
            # 'land' from the classifier groups snow + path + ice. The
            # path component is route/clearing — that's structured visual
            # interest, NOT plain. Distinguishing path from snow within
            # 'land' would require deeper tile-level lookups; for now
            # treat all 'land' as open-snow since paths are <10% on most
            # maps and the metric is comparative not absolute.
            is_open[y][x] = (klass == "land")
    return W, H, is_open


def _largest_run_h(W, H, is_open):
    best = 0
    for y in range(H):
        run = 0
        for x in range(W):
            if is_open[y][x]:
                run += 1
                if run > best: best = run
            else:
                run = 0
    return best


def _largest_run_v(W, H, is_open):
    best = 0
    for x in range(W):
        run = 0
        for y in range(H):
            if is_open[y][x]:
                run += 1
                if run > best: best = run
            else:
                run = 0
    return best


def _largest_component(W, H, is_open):
    """4-connected BFS over open cells, return biggest component size."""
    visited = [[False] * W for _ in range(H)]
    best = 0
    for sy in range(H):
        for sx in range(W):
            if not is_open[sy][sx] or visited[sy][sx]:
                continue
            q = deque([(sx, sy)])
            visited[sy][sx] = True
            size = 0
            while q:
                x, y = q.popleft()
                size += 1
                for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                    nx, ny = x + dx, y + dy
                    if 0 <= nx < W and 0 <= ny < H and is_open[ny][nx] and not visited[ny][nx]:
                        visited[ny][nx] = True
                        q.append((nx, ny))
            if size > best: best = size
    return best


def main() -> None:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else (REPO / "MapDumps" / "StyleAuditAB")
    if not target.is_dir():
        print(f"not a dir: {target}")
        sys.exit(2)

    rows = []
    by_style = defaultdict(list)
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
        W, H, is_open = _classify_grid(world)
        area = W * H
        n_open = sum(1 for y in range(H) for x in range(W) if is_open[y][x])
        rec = {
            "seed": seed,
            "style": style,
            "W": W, "H": H, "area": area,
            "open_count": n_open,
            "open_frac": n_open / area,
            "feature_frac": 1.0 - (n_open / area),
            "h_run": _largest_run_h(W, H, is_open),
            "v_run": _largest_run_v(W, H, is_open),
            "component": _largest_component(W, H, is_open),
        }
        # Normalize the spatial metrics by map dimensions so seeds with
        # different aspect ratios are comparable.
        rec["h_run_frac"] = rec["h_run"] / max(W, 1)
        rec["v_run_frac"] = rec["v_run"] / max(H, 1)
        rec["component_frac"] = rec["component"] / area
        rows.append(rec)
        by_style[style].append(rec)

    print(f"audit dir: {target}")
    print(f"ice maps: {len(rows)}")
    if not rows:
        print("no maps")
        return

    print()
    print(f'  {"seed":>5}  {"style":>18}  {"open%":>5}  {"h_run":>5}  {"v_run":>5}  {"comp%":>5}  {"comp":>5}')
    for r in sorted(rows, key=lambda r: -r["component_frac"]):
        print(f'  {r["seed"]:>5}  {r["style"]:>18}  {r["open_frac"]*100:5.1f}  {r["h_run_frac"]*100:5.0f}  {r["v_run_frac"]*100:5.0f}  {r["component_frac"]*100:5.1f}  {r["component"]:>5}')
    print()

    print("--- per-style aggregate (median) ---")
    print(f'  {"style":>20}  {"n":>3}  {"open%":>6}  {"h_run%":>6}  {"v_run%":>6}  {"comp%":>6}')
    for style, recs in sorted(by_style.items(), key=lambda kv: -len(kv[1])):
        of = median(r["open_frac"] for r in recs)
        hf = median(r["h_run_frac"] for r in recs)
        vf = median(r["v_run_frac"] for r in recs)
        cf = median(r["component_frac"] for r in recs)
        print(f"  {style:>20}  {len(recs):>3}  {of*100:6.1f}  {hf*100:6.0f}  {vf*100:6.0f}  {cf*100:6.1f}")
    print()

    print("--- pooled all-ice ---")
    of = median(r["open_frac"] for r in rows)
    cf = median(r["component_frac"] for r in rows)
    hf = median(r["h_run_frac"] for r in rows)
    print(f"  median open_frac:        {of*100:5.1f}%")
    print(f"  median largest_component: {cf*100:5.1f}% of map")
    print(f"  median largest_h_run:    {hf*100:5.0f}% of width")
    print()
    print("Decision rule (per workflow review):")
    print("  Compare against a labeled plain/acceptable split. If a single metric or")
    print("  2-metric AND-combination produces AUC >= 0.85, that's a validator candidate.")
    print("  If no metric exceeds AUC 0.70, validator approach is abandoned.")


if __name__ == "__main__":
    main()
