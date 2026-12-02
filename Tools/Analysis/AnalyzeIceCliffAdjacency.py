"""Analyse shipped ice CF1 maps and emit a cliff adjacency table.

Reads every Run/Data/Amiga/mapmNN.map with the "ice" tileset prefix, walks
each detected cliff cluster column-by-column to extract vertical *strips*
(top-to-bottom tile-id sequences), tallies horizontal-adjacency frequencies
between strips, infers a role per strip, and tallies tile ids 50-73 (the
river-coupled cliff-foot tiles) found at and around cliff feet.

Outputs:
  Tools/Generated/ice-cliff-adjacency.json  - load-bearing data for
      Cliff.js Schema v2 + TileTagger "Import from analysis".
  Tools/Generated/ice-cliff-adjacency.md    - human-readable companion.

Imports from AnalyzeShippedCliffs.py rather than copying.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import AnalyzeShippedCliffs as ascf

REPO = Path(__file__).resolve().parent.parent.parent
DATA_DIR = REPO / "Run" / "Data" / "Amiga"
OUT_DIR = REPO / "Tools" / "Generated"

ICE_CLIFF_TILES = ascf.CLIFF_TILES["ice"]

# Tiles the user identified as river-coupled cliff-foot variants.
# 64-68 = base of cliff sitting on water/bank
# 50-51, 69-73 = adjacent river-edge transitions paired with the cliff foot.
RIVER_FOOT_TILES = set(range(50, 52)) | set(range(64, 74))


def discover_ice_maps() -> list[Path]:
    return sorted(p for p in DATA_DIR.glob("mapm*.map")
                  if p.read_bytes()[:3].decode("ascii", errors="replace").lower() == "ice")


def column_strips(cluster: dict, world: dict) -> dict[int, dict]:
    """Per-column extraction inside a cluster.

    Returns { x: { topY: int, tiles: [int, ...] } } for every column the cluster
    spans. Only contiguous vertical runs of cliff cells in that column are
    returned -- if a column has two separate cliff bands they're merged into
    one strip from the topmost to the bottommost cliff cell, with non-cliff
    cells skipped (which would indicate an upstream segmentation issue and is
    flagged in the output).
    """
    by_col: dict[int, list[tuple[int, int]]] = defaultdict(list)
    for x, y, tid in cluster["cells"]:
        by_col[x].append((y, tid))

    strips: dict[int, dict] = {}
    for x, entries in by_col.items():
        entries.sort()
        topY = entries[0][0]
        tiles = [tid for _, tid in entries]
        strips[x] = {"topY": topY, "tiles": tiles}
    return strips


def strip_id(strip: dict) -> str:
    """Stable string id from the strip's tile sequence."""
    return "_".join(str(t) for t in strip["tiles"])


def role_for(strip_id_str: str, neighbour_left: int | None,
             neighbour_right: int | None, this_topY: int,
             leftY: int | None, rightY: int | None) -> str:
    """Heuristic role assignment from immediate neighbourhood."""
    no_left = neighbour_left is None
    no_right = neighbour_right is None
    delta_right = (rightY - this_topY) if rightY is not None else 0
    delta_left = (this_topY - leftY) if leftY is not None else 0

    if no_left and no_right:
        return "isolated"
    if no_left:
        return "leftCap"
    if no_right:
        return "rightCap"
    if delta_right > 0:
        return "stepDown"
    if delta_right < 0:
        return "stepUp"
    if delta_left != 0:
        # interior, but the previous column was a step
        return "body"
    return "body"


# Stairs signature (3-wide x 4-tall). Detected post-hoc by tile pattern.
STAIRS_ROWS = [(145, 146, 147), (165, 166, 167), (185, 186, 187), (205, 206, 207)]


def is_stairs_strip(tiles: list[int]) -> bool:
    if len(tiles) != 4:
        return False
    for r in range(4):
        if tiles[r] in STAIRS_ROWS[r]:
            continue
        return False
    return True


def canonical_strip_name(strip_id_str: str, used: dict[str, int]) -> str:
    """Map a tile-id sequence to a stable diff-friendly name.

    body_v0/v1/...  for normal bodies
    step_down / step_up  inferred role-based names get unique suffixes if multiple
    The actual mapping is built incrementally; the output JSON keys are stable
    across runs because the assignment is deterministic in tile-id order.
    """
    return strip_id_str  # placeholder; stable names assigned in build_palette


def build_palette(strip_records: list[dict]) -> dict[str, dict]:
    """Group strips by tile sequence, assign stable names, count occurrences."""
    by_id: dict[str, dict] = {}
    for rec in strip_records:
        sid = rec["sid"]
        if sid not in by_id:
            by_id[sid] = {
                "tiles": rec["tiles"],
                "height": len(rec["tiles"]),
                "occurrences": 0,
                "rolesObserved": Counter(),
                "perMapCounts": Counter(),
                "isStairs": is_stairs_strip(rec["tiles"]),
            }
        rec_entry = by_id[sid]
        rec_entry["occurrences"] += 1
        rec_entry["rolesObserved"][rec["role"]] += 1
        rec_entry["perMapCounts"][rec["mapName"]] += 1

    # Assign stable names: stairs first, then by total occurrences desc within
    # role family.
    name_counter: dict[str, int] = defaultdict(int)
    naming: dict[str, str] = {}

    def claim_name(family: str) -> str:
        n = name_counter[family]
        name_counter[family] += 1
        return f"{family}_v{n}" if family in ("body", "stairs") else (
            family if n == 0 else f"{family}_v{n}")

    # Determine each strip's "primary" role (most-observed role).
    primary: dict[str, str] = {}
    for sid, entry in by_id.items():
        if entry["isStairs"]:
            primary[sid] = "stairs"
            continue
        roles = entry["rolesObserved"]
        primary[sid] = roles.most_common(1)[0][0] if roles else "body"

    # Sort sids so naming is stable run-to-run.
    role_order = ["stairs", "leftCap", "rightCap", "body", "stepDown",
                  "stepUp", "isolated"]
    sorted_sids = sorted(by_id.keys(),
                         key=lambda s: (role_order.index(primary[s])
                                        if primary[s] in role_order else 99,
                                        -by_id[s]["occurrences"], s))

    for sid in sorted_sids:
        family = primary[sid]
        if family in ("leftCap", "rightCap"):
            naming[sid] = claim_name("body" if False else family)
        elif family == "body":
            naming[sid] = claim_name("body")
        elif family == "stepDown":
            naming[sid] = claim_name("step_down")
        elif family == "stepUp":
            naming[sid] = claim_name("step_up")
        elif family == "stairs":
            naming[sid] = claim_name("stairs")
        else:
            naming[sid] = claim_name("isolated")

    palette: dict[str, dict] = {}
    for sid, entry in by_id.items():
        name = naming[sid]
        palette[name] = {
            "tiles": entry["tiles"],
            "height": entry["height"],
            "occurrences": entry["occurrences"],
            "rolesObserved": dict(entry["rolesObserved"]),
            "perMapCounts": dict(entry["perMapCounts"]),
            "primaryRole": primary[sid],
            "isStairs": entry["isStairs"],
            "stripIdRaw": sid,
        }
    # Reverse-lookup for adjacency emission.
    palette["__rawToName"] = {sid: naming[sid] for sid in by_id}
    return palette


def collect_river_foot_tallies(world: dict, clusters: list[dict]
                               ) -> dict[str, list[dict]]:
    """For every cliff cluster, look at the row immediately below the deepest
    cliff cell of each column, and the columns flanking the cluster horizontally.
    Tally tile ids in RIVER_FOOT_TILES that appear there.
    """
    tiles = world["tiles"]
    height = world["height"]
    width = world["width"]

    below_counter: Counter = Counter()
    inside_counter: Counter = Counter()
    flank_counter: Counter = Counter()

    for cluster in clusters:
        # Inside-cluster: any river-foot tile actually present in the
        # cliff bbox (these are tile ids 50-73 painted *as part of* a cliff).
        for x, y, tid in cluster["cells"]:
            if tid in RIVER_FOOT_TILES:
                inside_counter[tid] += 1

        # Per-column "below" sample: row right below deepest cliff cell.
        by_col: dict[int, list[int]] = defaultdict(list)
        for x, y, _ in cluster["cells"]:
            by_col[x].append(y)
        for x, ys in by_col.items():
            below_y = max(ys) + 1
            if 0 <= below_y < height:
                tid = tiles[below_y][x] & 0x1FF
                if tid in RIVER_FOOT_TILES:
                    below_counter[tid] += 1

        # Flank columns: row of the topmost cell in each flank column adjacent
        # to the cluster bbox.
        flank_xs = [cluster["minX"] - 1, cluster["maxX"] + 1]
        for fx in flank_xs:
            if fx < 0 or fx >= width:
                continue
            for y in range(cluster["minY"], cluster["maxY"] + 1):
                tid = tiles[y][fx] & 0x1FF
                if tid in RIVER_FOOT_TILES:
                    flank_counter[tid] += 1

    return {
        "inside": [{"tile": t, "count": c}
                   for t, c in sorted(inside_counter.items())],
        "below":  [{"tile": t, "count": c}
                   for t, c in sorted(below_counter.items())],
        "flank":  [{"tile": t, "count": c}
                   for t, c in sorted(flank_counter.items())],
    }


# Foot tiles that mark a "wet" cliff column: 64 (leftEnd), 65/66/67 (middles),
# 68 (rightEnd).
FOOT_TILES = set(range(64, 69))


def collect_wet_runs(world: dict, clusters: list[dict],
                     map_name: str) -> list[dict]:
    """For each cliff cluster, build the contiguous runs of columns whose
    foot row carries a river-foot tile (64-68).

    Note: river-foot tiles aren't in ICE_CLIFF_TILES so cluster["cells"] won't
    include them. The shipped placement pattern is: cluster cells stop at the
    last cliff-tile row of the column, the foot tile sits at row max_y+1, and
    the "below the foot" tile (the run-end ice pieces 69-73 etc, or raw
    snow in middles) sits at row max_y+2. We detect wet columns by sniffing
    the foot row directly.

    Per run: foot tile sequence, below-foot tile sequence, footY per column,
    leftEnd / middle / rightEnd below-tile shortcuts.
    """
    tiles = world["tiles"]
    height = world["height"]
    runs: list[dict] = []

    for cluster in clusters:
        by_col: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for x, y, tid in cluster["cells"]:
            by_col[x].append((y, tid))

        col_info: dict[int, dict] = {}
        for x, entries in by_col.items():
            entries.sort()
            top_y, _ = entries[0]
            cliff_bot_y, _ = entries[-1]
            foot_y = cliff_bot_y + 1
            foot_tid = (tiles[foot_y][x] & 0x1FF) if foot_y < height else None
            col_info[x] = {
                "topY": top_y,
                "cliffBotY": cliff_bot_y,
                "footY": foot_y,
                "footTile": foot_tid,
                "isWet": foot_tid in FOOT_TILES,
            }

        cluster_max_y = cluster["maxY"]
        xs = sorted(col_info.keys())
        run_cols: list[int] = []

        def flush():
            if not run_cols:
                return
            foot_tiles = [col_info[x]["footTile"] for x in run_cols]
            below_tiles: list[int | None] = []
            for x in run_cols:
                by = col_info[x]["footY"] + 1
                below_tiles.append((tiles[by][x] & 0x1FF) if by < height else None)
            # footRowRelative: 0 = cliff bottom one row above cluster's
            # deepest body row (i.e. foot is "promoted" by one), 1 = cliff
            # bottom is at cluster_max_y (foot sits at max_y+1, the "normal"
            # position), etc.
            foot_rows = [col_info[x]["cliffBotY"] - cluster_max_y
                         for x in run_cols]
            runs.append({
                "map": map_name,
                "minX": run_cols[0],
                "maxX": run_cols[-1],
                "length": len(run_cols),
                "footTiles": foot_tiles,
                "belowTiles": below_tiles,
                "leftEndBelow": below_tiles[0],
                "middleBelow": below_tiles[1:-1] if len(below_tiles) >= 2 else [],
                "rightEndBelow": below_tiles[-1] if len(below_tiles) >= 2 else None,
                "footRowsRelative": foot_rows,
                "clusterMaxY": cluster_max_y,
            })

        for x in xs:
            if col_info[x]["isWet"]:
                if run_cols and x == run_cols[-1] + 1:
                    run_cols.append(x)
                else:
                    flush()
                    run_cols = [x]
            else:
                flush()
                run_cols = []
        flush()

    return runs


def analyse(maps: list[Path], strict_unknown: bool) -> dict:
    strip_records: list[dict] = []
    adjacency: Counter = Counter()
    river_foot_total = {"inside": Counter(), "below": Counter(),
                        "flank": Counter()}
    sources: list[str] = []
    unknown_tiles: dict[str, set[int]] = defaultdict(set)
    delta_warnings: list[str] = []
    wet_runs: list[dict] = []

    for path in maps:
        basename = path.stem
        world = ascf.load_map(path)
        if world is None:
            continue
        if world["prefix"] != "ice":
            continue
        sources.append(basename)
        clusters = ascf.find_cliff_clusters(world)
        if not clusters:
            continue

        for cluster in clusters:
            # Sanity: any cell with tile id outside ICE_CLIFF_TILES is a
            # boundary symptom.
            for _, _, tid in cluster["cells"]:
                if tid not in ICE_CLIFF_TILES:
                    unknown_tiles[basename].add(tid)

            strips = column_strips(cluster, world)
            xs = sorted(strips.keys())

            for i, x in enumerate(xs):
                strip = strips[x]
                left_x = xs[i - 1] if i > 0 and xs[i - 1] == x - 1 else None
                right_x = xs[i + 1] if i + 1 < len(xs) and xs[i + 1] == x + 1 else None
                left_strip = strips[left_x] if left_x is not None else None
                right_strip = strips[right_x] if right_x is not None else None

                sid = strip_id(strip)
                role = role_for(
                    sid,
                    left_x, right_x,
                    strip["topY"],
                    left_strip["topY"] if left_strip else None,
                    right_strip["topY"] if right_strip else None,
                )
                strip_records.append({
                    "sid": sid,
                    "tiles": strip["tiles"],
                    "role": role,
                    "topY": strip["topY"],
                    "mapName": basename,
                    "x": x,
                })

                if right_strip is not None:
                    delta = right_strip["topY"] - strip["topY"]
                    if delta < -1 or delta > 1:
                        delta_warnings.append(
                            f"{basename} at x={x}: deltaTopY={delta}")
                    adjacency[(sid, strip_id(right_strip), delta)] += 1

        foot = collect_river_foot_tallies(world, clusters)
        for k in foot:
            for entry in foot[k]:
                river_foot_total[k][entry["tile"]] += entry["count"]

        wet_runs.extend(collect_wet_runs(world, clusters, basename))

    palette = build_palette(strip_records)
    raw_to_name = palette.pop("__rawToName")

    adjacency_list = []
    for (left_sid, right_sid, delta), count in adjacency.most_common():
        adjacency_list.append({
            "left": raw_to_name.get(left_sid, left_sid),
            "right": raw_to_name.get(right_sid, right_sid),
            "deltaTopY": delta,
            "count": count,
        })

    role_assignment_suggested = {
        name: entry["primaryRole"]
        for name, entry in palette.items()
    }

    result = {
        "sourceMaps": sources,
        "strips": palette,
        "adjacency": adjacency_list,
        "roleAssignmentSuggested": role_assignment_suggested,
        "riverFoot": {
            "inside": [{"tile": t, "count": c}
                       for t, c in sorted(river_foot_total["inside"].items())],
            "below":  [{"tile": t, "count": c}
                       for t, c in sorted(river_foot_total["below"].items())],
            "flank":  [{"tile": t, "count": c}
                       for t, c in sorted(river_foot_total["flank"].items())],
        },
        "wetRuns": wet_runs,
        "warnings": {
            "deltaTopYOutsideRange": delta_warnings,
            "unknownClusterTiles": {k: sorted(v) for k, v in unknown_tiles.items()},
        },
    }

    if not sources:
        raise SystemExit("No ice maps found in Run/Data/Amiga/")
    if strict_unknown and unknown_tiles:
        msg = ", ".join(f"{k}: {sorted(v)}" for k, v in unknown_tiles.items())
        raise SystemExit(f"Unknown cliff cluster tiles encountered: {msg}")

    return result


def render_markdown(data: dict) -> str:
    lines: list[str] = []
    lines.append("# Ice cliff adjacency analysis")
    lines.append("")
    lines.append(f"Source maps: {', '.join(data['sourceMaps'])}")
    lines.append("")
    lines.append("## Strip palette")
    lines.append("")
    lines.append("| Strip | Tiles | Height | Occ | Roles observed |")
    lines.append("|-------|-------|--------|-----|----------------|")
    strips = sorted(data["strips"].items(),
                    key=lambda kv: (-kv[1]["occurrences"], kv[0]))
    for name, entry in strips:
        roles = ", ".join(f"{r}={c}" for r, c in
                          sorted(entry["rolesObserved"].items(),
                                 key=lambda kv: -kv[1]))
        lines.append(f"| {name} | {entry['tiles']} | {entry['height']} | "
                     f"{entry['occurrences']} | {roles} |")
    lines.append("")
    lines.append("## Adjacency frequency (left → right, deltaTopY)")
    lines.append("")
    lines.append("| Left | Right | dY | Count |")
    lines.append("|------|-------|----|-------|")
    for entry in data["adjacency"][:80]:
        lines.append(f"| {entry['left']} | {entry['right']} | "
                     f"{entry['deltaTopY']:+d} | {entry['count']} |")
    if len(data["adjacency"]) > 80:
        lines.append(f"| ... | ... | ... | ({len(data['adjacency']) - 80} more) |")
    lines.append("")
    lines.append("## Suggested roles")
    lines.append("")
    for name, role in sorted(data["roleAssignmentSuggested"].items()):
        lines.append(f"- {name}: {role}")
    lines.append("")
    lines.append("## River-foot tile tallies")
    lines.append("")
    for bucket in ("inside", "below", "flank"):
        entries = data["riverFoot"][bucket]
        if not entries:
            lines.append(f"- {bucket}: (none)")
            continue
        flat = ", ".join(f"{e['tile']}×{e['count']}" for e in entries)
        lines.append(f"- {bucket}: {flat}")
    lines.append("")
    runs = sorted(data.get("wetRuns", []),
                  key=lambda r: (-r["length"], r["map"], r["minX"]))
    if runs:
        lines.append("## Wet runs (cliff columns with foot tile in 64-68)")
        lines.append("")
        lines.append("| Map | x range | len | foot tiles | below tiles | foot rows | "
                     "leftEnd↓ | middle↓ | rightEnd↓ |")
        lines.append("|-----|---------|-----|-----------|-------------|-----------|"
                     "----------|---------|-----------|")
        for r in runs:
            foot_str = " ".join(str(t) for t in r["footTiles"])
            below_str = " ".join("." if t is None else str(t) for t in r["belowTiles"])
            rows_str = " ".join(str(v) for v in r["footRowsRelative"])
            mid_str = ",".join(str(t) for t in r["middleBelow"]) or "-"
            right_str = "-" if r["rightEndBelow"] is None else str(r["rightEndBelow"])
            lines.append(f"| {r['map']} | {r['minX']}..{r['maxX']} | {r['length']} | "
                         f"{foot_str} | {below_str} | {rows_str} | "
                         f"{r['leftEndBelow']} | {mid_str} | {right_str} |")
        lines.append("")
    if data["warnings"]["deltaTopYOutsideRange"]:
        lines.append("## Warnings: deltaTopY outside ±1")
        for w in data["warnings"]["deltaTopYOutsideRange"][:30]:
            lines.append(f"- {w}")
        lines.append("")
    if data["warnings"]["unknownClusterTiles"]:
        lines.append("## Warnings: unknown cluster tiles")
        for m, tiles in data["warnings"]["unknownClusterTiles"].items():
            lines.append(f"- {m}: {tiles}")
        lines.append("")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--maps", nargs="*", default=None,
                        help="Map basenames; default = every ice map")
    parser.add_argument("--strict-unknown", action="store_true",
                        help="Exit non-zero if any cluster tile id is "
                             "outside ICE_CLIFF_TILES")
    parser.add_argument("--out-dir", default=str(OUT_DIR))
    args = parser.parse_args()

    if args.maps:
        maps = [DATA_DIR / f"{m}.map" for m in args.maps]
    else:
        maps = discover_ice_maps()

    data = analyse(maps, args.strict_unknown)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    json_path = out_dir / "ice-cliff-adjacency.json"
    md_path = out_dir / "ice-cliff-adjacency.md"
    json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    md_path.write_text(render_markdown(data), encoding="utf-8")

    print(f"sourceMaps={len(data['sourceMaps'])} "
          f"strips={len(data['strips'])} "
          f"adjacencyEntries={len(data['adjacency'])}")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
