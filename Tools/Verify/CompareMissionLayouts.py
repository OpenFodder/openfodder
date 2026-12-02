"""Compare native-saved mission layouts (file-reader only).

Inputs contain ``*.mapgen.json`` sidecars and sibling native ``.map``/``.spt``
artifacts. Mission descriptors and terrain vectors remain separate; distances
are similarity diagnostics, never gameplay-quality scores.
"""
from __future__ import annotations

import argparse
import html
import importlib.util
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS / "Lib"))
from cf1_loader import load_map  # noqa: E402

_spec = importlib.util.spec_from_file_location("terrain_vectors", TOOLS / "Analysis" / "TerrainVarietyVectors.py")
_tv = importlib.util.module_from_spec(_spec)
assert _spec and _spec.loader
_spec.loader.exec_module(_tv)


def point(value):
    if isinstance(value, dict) and isinstance(value.get("x"), (int, float)) and isinstance(value.get("y"), (int, float)):
        return float(value["x"]), float(value["y"])
    if isinstance(value, (list, tuple)) and len(value) >= 2 and all(isinstance(x, (int, float)) for x in value[:2]):
        return float(value[0]), float(value[1])
    return None


def _profile(meta, ctx):
    random = meta.get("random") if isinstance(meta.get("random"), dict) else {}
    return str(ctx.get("profile") or random.get("profile") or meta.get("profile") or "")


def _biome(world, profile):
    if profile == "grammar_beach" or (world["prefix"] == "jun" and world.get("sub_variant") == "sub1"):
        return "Beach"
    return world["biome"]


def _find_spt(meta_path, meta):
    stem = meta_path.name.removesuffix(".mapgen.json")
    candidate = meta_path.parent / (stem + ".spt")
    return candidate if candidate.is_file() else None


def occupancy(points, width, height):
    cells = [0] * 16
    for x, y in points:
        cells[min(3, max(0, int(x * 4 / width))) +
              4 * min(3, max(0, int(y * 4 / height)))] += 1
    return cells


def _mission_features(meta, ctx, world):
    placements = ctx.get("liveStructurePlacements", [])
    if not isinstance(placements, list): placements = []
    positions, buildings, purposes = [], Counter(), Counter()
    for item in placements:
        if not isinstance(item, dict): continue
        rect = item.get("rect") if isinstance(item.get("rect"), dict) else {}
        if not all(isinstance(rect.get(k), (int, float)) for k in ("minX", "minY", "maxX", "maxY")):
            raise ValueError("live structure is missing its placed rectangle")
        positions.append(((rect["minX"] + rect["maxX"]) / 2,
                          (rect["minY"] + rect["maxY"]) / 2))
        spec = item.get("spec") if isinstance(item.get("spec"), dict) else {}
        buildings[str(spec.get("building", item.get("building", "unknown")))] += 1
        purposes[str(item.get("purpose", "unknown"))] += 1
    w, h = world["width"], world["height"]
    building_cells = occupancy(positions, w, h)
    pair_distances = [math.hypot(x - xx, y - yy) / max(1.0, math.hypot(w, h))
                      for i, (x, y) in enumerate(positions) for xx, yy in positions[i + 1:]]
    # A distant outlier can satisfy map span while all other buildings cluster.
    # Nearest-neighbour distance measures that local crowding separately.
    nearest = [min(math.dist(p, other) for j, other in enumerate(positions) if i != j)
               for i, p in enumerate(positions)] if len(positions) > 1 else []
    plan = ((ctx.get("grammarPlan") or {}).get("routePlan") or {})
    if not isinstance(plan, dict): plan = {}
    accepted = ctx.get("acceptedSeedReport") if isinstance(ctx.get("acceptedSeedReport"), dict) else {}
    reach = accepted.get("reachability") if isinstance(accepted.get("reachability"), dict) else {}
    route_points = [point(p) for p in plan.get("routePath", [])] if isinstance(plan.get("routePath"), list) else []
    route_points = [p for p in route_points if p]
    route_grid = occupancy(route_points, w, h)
    route_grid = [v / max(1, len(route_points)) for v in route_grid]
    metrics = ctx.get("metrics") if isinstance(ctx.get("metrics"), dict) else {}
    counts = metrics.get("counts") if isinstance(metrics.get("counts"), dict) else {}
    route_cells = len(route_points) or reach.get("routePathCells") or counts.get("path", 0)
    return {"count": len(placements), "buildings": dict(buildings), "purposes": dict(purposes), "occupancy4x4": building_cells,
            "nearestDistanceMeanTiles": sum(nearest) / len(nearest) if nearest else None,
            "nearestDistanceMinTiles": min(nearest) if nearest else None,
            "pairwiseDistanceMean": sum(pair_distances) / len(pair_distances) if pair_distances else 0.0,
            "positionsNormalized": [[round(x / max(1, w), 6), round(y / max(1, h), 6)] for x, y in positions],
            "route": {"occupancy4x4": route_grid, "pathCells": route_cells, "pathCount": counts.get("paths", reach.get("routeLegs", 0)),
                      "legs": len(plan.get("legs", [])) if isinstance(plan.get("legs"), list) else reach.get("routeLegs", 0),
                      "branches": len(plan.get("branches", [])) if isinstance(plan.get("branches"), list) else 0,
                      "coverage": (metrics.get("coverage") or {}).get("path", 0)}}


def feature(path: Path) -> dict:
    try: meta = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError) as exc: raise ValueError(f"unreadable metadata {path}: {exc}")
    ctx = meta.get("context") if isinstance(meta.get("context"), dict) else meta
    if not ctx.get("materialized") or not (ctx.get("liveValidation") or {}).get("ok"):
        raise ValueError(f"map has not passed live materialization validation: {path}")
    stem = path.name.removesuffix(".mapgen.json")
    map_path, spt_path = path.parent / (stem + ".map"), _find_spt(path, meta)
    if not map_path.is_file(): raise ValueError(f"missing map for {path}: {map_path}")
    if not spt_path: raise ValueError(f"missing spt for {path}")
    world = load_map(map_path)
    if not world: raise ValueError(f"invalid CF1 map: {map_path}")
    terrain = _tv.record(map_path)
    if not terrain: raise ValueError(f"terrain vector failed: {map_path}")
    profile = _profile(meta, ctx)
    random = meta.get("random") if isinstance(meta.get("random"), dict) else {}
    seed = next((v for v in (ctx.get("requestedSeed"), ctx.get("selectedSeed"),
                random.get("selectedSeed"), random.get("seed"), meta.get("seed")) if v is not None), None)
    png = map_path.parent / (stem + ".png")
    return {"name": map_path.name, "request": stem, "path": str(path.resolve()), "mapPath": str(map_path.resolve()), "sptPath": str(spt_path.resolve()),
            "png": str(png.resolve()) if png.is_file() else None, "seed": seed, "profile": profile, "biome": _biome(world, profile),
            "width": world["width"], "height": world["height"], "mission": _mission_features(meta, ctx, world),
            "terrain": {"fractions": terrain["fractions"], "grid8x8": terrain["grid8x8"]}}


def collect(root: Path) -> list[dict]:
    paths = sorted(root.rglob("*.mapgen.json")) if root.is_dir() else [root]
    rows = [feature(p) for p in paths]
    if not rows: raise ValueError(f"no mapgen sidecars found under {root}")
    return rows


def vec_distance(a, b): return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))


def terrain_distance(a, b):
    left = [value for cell in a for value in cell]
    right = [value for cell in b for value in cell]
    return vec_distance(left, right)


def mission_distance(a, b):
    am, bm = a["mission"], b["mission"]
    values = [vec_distance(am["occupancy4x4"], bm["occupancy4x4"]) / max(1, am["count"], bm["count"]),
              abs(am["count"] - bm["count"]) / max(1, am["count"], bm["count"]),
              abs(am["pairwiseDistanceMean"] - bm["pairwiseDistanceMean"]),
              abs(am["route"]["pathCells"] - bm["route"]["pathCells"]) / max(1, am["route"]["pathCells"], bm["route"]["pathCells"]),
              abs(am["route"]["pathCount"] - bm["route"]["pathCount"]) / max(1, am["route"]["pathCount"], bm["route"]["pathCount"]),
              vec_distance(am["route"]["occupancy4x4"], bm["route"]["occupancy4x4"])]
    return sum(values) / len(values)


def nearest(rows, metric="mission"):
    distance = mission_distance if metric == "mission" else lambda a, b: terrain_distance(a["terrain"]["grid8x8"], b["terrain"]["grid8x8"])
    groups = defaultdict(list)
    for row in rows: groups[row["biome"]].append(row)
    result = {}
    for biome, items in groups.items():
        result[biome] = []
        for row in items:
            peers = [other for other in items if other is not row]
            other = min(peers, key=lambda x: distance(row, x)) if peers else None
            result[biome].append({"map": row["request"], "nearestMap": other["request"] if other else None,
                                  "distance": round(distance(row, other), 6) if other else None})
    return result


def compare(left, right):
    lb, rb = {x["request"]: x for x in left}, {x["request"]: x for x in right}
    pairs = []
    for request in sorted(set(lb) & set(rb)):
        a, b = lb[request], rb[request]
        if a["biome"] != b["biome"]: continue
        pairs.append({"request": request, "biome": a["biome"], "missionDistance": round(mission_distance(a, b), 6),
                      "terrainDistance": round(terrain_distance(a["terrain"]["grid8x8"], b["terrain"]["grid8x8"]), 6),
                      "leftStructures": a["mission"]["count"], "rightStructures": b["mission"]["count"],
                      "leftRoutePathCells": a["mission"]["route"]["pathCells"], "rightRoutePathCells": b["mission"]["route"]["pathCells"]})
    return {"matchedRequests": len(pairs), "pairs": pairs}


def write_html(report, path):
    rows = []
    for pair in report["comparison"]["pairs"]:
        left = next(x for x in report["left"] if x["request"] == pair["request"]); right = next(x for x in report["right"] if x["request"] == pair["request"])
        def link(row): return f'<a href="{html.escape(Path(row["png"]).as_uri())}">{html.escape(Path(row["png"]).name)}</a>' if row["png"] else "(no PNG)"
        rows.append(f'<tr><td>{html.escape(pair["biome"])}</td><td>{html.escape(pair["request"])}</td><td>{link(left)}</td><td>{link(right)}</td><td>{pair["missionDistance"]:.4f}</td><td>{pair["terrainDistance"]:.4f}</td></tr>')
    path.write_text('<meta charset="utf-8"><title>Mission layout comparison</title><h1>Mission layout comparison</h1><p>Mission and terrain distances are structural similarity diagnostics, not gameplay-quality scores.</p><table border="1"><tr><th>Biome</th><th>Request</th><th>Left PNG</th><th>Right PNG</th><th>Mission distance</th><th>Terrain distance</th></tr>' + "".join(rows) + '</table>', encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path); parser.add_argument("right", type=Path); parser.add_argument("--output-dir", type=Path, default=Path("MissionLayoutComparison"))
    args = parser.parse_args()
    try: left, right = collect(args.left), collect(args.right)
    except ValueError as exc: parser.error(str(exc))
    report = {"schema": 2, "note": "Mission and terrain descriptors are transparent proxies; scores do not measure gameplay quality.", "left": left, "right": right,
              "nearestWithinBiome": {"left": nearest(left), "right": nearest(right)},
              "nearestTerrainWithinBiome": {"left": nearest(left, "terrain"), "right": nearest(right, "terrain")},
              "comparison": compare(left, right)}
    args.output_dir.mkdir(parents=True, exist_ok=True)
    (args.output_dir / "comparison.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_html(report, args.output_dir / "comparison.html")
    print(json.dumps({"left": len(left), "right": len(right), "matchedRequests": report["comparison"]["matchedRequests"], "output": str(args.output_dir.resolve())}, indent=2))


if __name__ == "__main__": main()
