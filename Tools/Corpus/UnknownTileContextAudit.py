"""Audit rendered and semantic context for unresolved original-map tile IDs.

This is a companion to OriginalMapStyleAudit. It does not change tile
classification. It gathers evidence for the highest-use unknown visual tiles so
we can decide whether each ID belongs in TileGroups, smoother/runtime data, or a
dynamic-terrain grammar pass.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Iterable

try:
    from PIL import Image, ImageDraw
except ImportError:  # pragma: no cover - optional reporting aid
    Image = None
    ImageDraw = None

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "Lib"))

from cf1_loader import load_map, repo_root  # noqa: E402
from tile_semantics import FEATURE_NAMES, build_semantics, tilegroup_references  # noqa: E402


DEFAULT_VARIANTS = ("jun_sub0", "jun_sub1", "ice_sub0")
VISUAL_CLASSES = ("land", "water", "tree", "decor", "building", "cliff", "other")
KEYPOINT_GROUPS = ("players", "objectives", "structures", "enemies", "pickups", "vehicles", "hostages", "extraction")
VARIANT_TILESET_DIR = {
    "jun_sub0": Path("Jungle") / "Amiga_sub0",
    "jun_sub1": Path("Jungle") / "Amiga_sub1",
    "ice_sub0": Path("Ice") / "Amiga_sub0",
}
VISUAL_SIGILS = {
    "land": "G",
    "water": "W",
    "tree": "T",
    "decor": "D",
    "building": "B",
    "cliff": "C",
    "other": "?",
}


def r(value: float | int | None, digits: int = 3):
    if value is None:
        return None
    return round(float(value), digits)


def percent(value: float | int | None) -> str:
    if value is None:
        return "n/a"
    return f"{float(value) * 100:.1f}%"


def parse_variants(raw: str | None) -> set[str]:
    if not raw:
        return set(DEFAULT_VARIANTS)
    return {item.strip() for item in raw.split(",") if item.strip()}


def terrain_variant(world: dict) -> str:
    return f"{world['prefix']}_{world.get('sub_variant') or 'sub0'}"


def tile_id_grid(world: dict) -> list[list[int]]:
    return [[tile & 0x1FF for tile in row] for row in world["tiles"]]


def count_fractions(counts: Counter, total: int) -> dict[str, float]:
    if total <= 0:
        return {}
    return {str(key): r(count / total, 5) for key, count in sorted(counts.items(), key=lambda item: str(item[0]))}


def top_counter(counts: Counter, limit: int = 20) -> list[dict]:
    return [{"id": int(key), "count": int(value)} for key, value in counts.most_common(limit)]


def percentile(values: list[float], pct: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * (pct / 100.0)
    low = math.floor(pos)
    high = math.ceil(pos)
    if low == high:
        return ordered[int(pos)]
    weight = pos - low
    return ordered[low] * (1.0 - weight) + ordered[high] * weight


def range_summary(values: Iterable[float | int | None], digits: int = 2) -> dict:
    cleaned = [float(value) for value in values if isinstance(value, (int, float)) and not isinstance(value, bool)]
    if not cleaned:
        return {"n": 0, "min": None, "p25": None, "median": None, "p75": None, "max": None, "mean": None}
    return {
        "n": len(cleaned),
        "min": r(min(cleaned), digits),
        "p25": r(percentile(cleaned, 25), digits),
        "median": r(percentile(cleaned, 50), digits),
        "p75": r(percentile(cleaned, 75), digits),
        "max": r(max(cleaned), digits),
        "mean": r(sum(cleaned) / len(cleaned), digits),
    }


def markdown_table(rows: list[list[object]]) -> str:
    if not rows:
        return ""
    lines = ["| " + " | ".join(str(value) for value in rows[0]) + " |"]
    lines.append("| " + " | ".join("---" for _ in rows[0]) + " |")
    for row in rows[1:]:
        lines.append("| " + " | ".join(str(value) for value in row) + " |")
    return "\n".join(lines)


def rel(path: Path | None, root: Path) -> str | None:
    if not path:
        return None
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.as_posix()


def nearest_distance(point: tuple[int, int], targets: list[tuple[int, int]]) -> int | None:
    if not targets:
        return None
    x, y = point
    return min(abs(x - tx) + abs(y - ty) for tx, ty in targets)


def keypoints_by_group(map_audit: dict) -> dict[str, list[tuple[int, int]]]:
    out = {}
    keypoints = map_audit.get("keyPoints", {})
    for group in KEYPOINT_GROUPS:
        points = []
        value = keypoints.get(group)
        if isinstance(value, list):
            points = [tuple(item) for item in value if isinstance(item, list) and len(item) == 2]
        elif isinstance(value, dict) and isinstance(value.get("tile"), list):
            points = [tuple(value["tile"])]
        out[group] = points
    return out


def window_cells(width: int, height: int, x: int, y: int, radius: int) -> Iterable[tuple[int, int]]:
    for yy in range(max(0, y - radius), min(height, y + radius + 1)):
        for xx in range(max(0, x - radius), min(width, x + radius + 1)):
            if xx == x and yy == y:
                continue
            yield xx, yy


def context_counts(ids: list[list[int]], semantics, x: int, y: int, radius: int) -> dict:
    height = len(ids)
    width = len(ids[0]) if height else 0
    visual: Counter[str] = Counter()
    passability: Counter[str] = Counter()
    tiles: Counter[int] = Counter()
    for xx, yy in window_cells(width, height, x, y, radius):
        tile_id = ids[yy][xx]
        visual[semantics.visual_class(tile_id)] += 1
        passability[semantics.passability_class(tile_id)] += 1
        tiles[tile_id] += 1
    total = sum(visual.values())
    return {
        "radius": radius,
        "cellCount": total,
        "visualCounts": {key: int(value) for key, value in sorted(visual.items())},
        "visualFractions": count_fractions(visual, total),
        "passabilityCounts": {key: int(value) for key, value in sorted(passability.items())},
        "passabilityFractions": count_fractions(passability, total),
        "topTileIds": top_counter(tiles, 12),
    }


def exact_window(ids: list[list[int]], semantics, x: int, y: int, radius: int = 2) -> dict:
    height = len(ids)
    width = len(ids[0]) if height else 0
    tile_rows = []
    visual_rows = []
    for yy in range(y - radius, y + radius + 1):
        tile_row = []
        visual_row = []
        for xx in range(x - radius, x + radius + 1):
            if 0 <= xx < width and 0 <= yy < height:
                tile_id = ids[yy][xx]
                tile_row.append(tile_id)
                visual_row.append(VISUAL_SIGILS.get(semantics.visual_class(tile_id), "?"))
            else:
                tile_row.append(None)
                visual_row.append(" ")
        tile_rows.append(tile_row)
        visual_rows.append("".join(visual_row))
    return {
        "tileIds": tile_rows,
        "visualSignature": visual_rows,
    }


def crop_cell(
    render_path: Path,
    world: dict,
    out_path: Path,
    x: int,
    y: int,
    pad: int,
) -> Path | None:
    if Image is None or not render_path.is_file():
        return None
    with Image.open(render_path) as src:
        width = int(world["width"])
        height = int(world["height"])
        cell_w = src.width / width
        cell_h = src.height / height
        cell_px = int(round(min(cell_w, cell_h)))
        left = max(0, int(round((x - pad) * cell_w)))
        top = max(0, int(round((y - pad) * cell_h)))
        right = min(src.width, int(round((x + pad + 1) * cell_w)))
        bottom = min(src.height, int(round((y + pad + 1) * cell_h)))
        if right <= left or bottom <= top:
            return None
        crop = src.crop((left, top, right, bottom))
        draw = ImageDraw.Draw(crop)
        marker_x = int(round((x * cell_w) - left))
        marker_y = int(round((y * cell_h) - top))
        draw.rectangle(
            [marker_x, marker_y, marker_x + cell_px - 1, marker_y + cell_px - 1],
            outline=(255, 0, 255),
            width=max(2, cell_px // 10),
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        crop.save(out_path)
        return out_path


def tile_image_path(variant: str, tile_id: int, root: Path) -> Path | None:
    subdir = VARIANT_TILESET_DIR.get(variant)
    if not subdir:
        return None
    path = root / subdir / f"Tile{tile_id:03d}.png"
    return path if path.is_file() else None


def make_contact_sheet(tile: dict, root: Path, out_path: Path) -> Path | None:
    if Image is None:
        return None
    sources = []
    tile_path = tile.get("tileImage")
    if tile_path:
        sources.append((root / tile_path, "tile"))
    for example in tile.get("examples", []):
        crop = example.get("crop")
        if crop:
            sources.append((root / crop, f"{example['map']} {example['tile'][0]},{example['tile'][1]}"))
    opened = []
    try:
        for path, label in sources:
            if path.is_file():
                image = Image.open(path).convert("RGB")
                opened.append((image, label))
        if not opened:
            return None
        thumb_w = 220
        thumb_h = 220
        label_h = 18
        cols = 3
        rows = math.ceil(len(opened) / cols)
        sheet = Image.new("RGB", (cols * thumb_w, rows * (thumb_h + label_h)), (245, 245, 245))
        draw = ImageDraw.Draw(sheet)
        for index, (image, label) in enumerate(opened):
            image.thumbnail((thumb_w, thumb_h))
            col = index % cols
            row = index // cols
            x = col * thumb_w + (thumb_w - image.width) // 2
            y = row * (thumb_h + label_h)
            draw.text((col * thumb_w + 4, y + 2), label, fill=(0, 0, 0))
            sheet.paste(image, (x, y + label_h))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sheet.save(out_path)
        return out_path
    finally:
        for image, _label in opened:
            image.close()


def classify_candidate(tile: dict) -> tuple[str, str, str]:
    passability = tile.get("passabilityClass")
    swap = tile.get("swapTarget")
    radius2 = tile.get("neighborContext", {}).get("2", {})
    visual_fracs = radius2.get("visualFractions", {})
    dominant_visual = max(visual_fracs.items(), key=lambda item: item[1])[0] if visual_fracs else "other"
    water = float(visual_fracs.get("water", 0))
    tree = float(visual_fracs.get("tree", 0))
    building = float(visual_fracs.get("building", 0))
    cliff = float(visual_fracs.get("cliff", 0))
    land = float(visual_fracs.get("land", 0))

    if swap:
        target_pass = swap.get("passabilityClass")
        if swap.get("engineWalkable") and target_pass not in ("blocked", "drop", "water"):
            return "dynamic_source", "dynamic", f"SWP target {swap.get('id')} becomes {target_pass}; mine as route/objective dynamic terrain."
        return "dynamic_source", "dynamic", f"SWP target {swap.get('id')} stays {target_pass}; classify after dynamic-pair review."

    if passability in ("water", "mixed_water") or water >= 0.45:
        return "inspect_water_or_bank", "water", "HIT/BHT or nearby context is water-heavy."
    if passability in ("drop", "mixed_drop"):
        return "inspect_cliff_or_drop", "cliff", "HIT/BHT is drop-heavy."
    if passability in ("ground", "rough", "slow_ground", "soft_hazard", "mixed_hazard"):
        return "inspect_and_tag", "land", f"Ground-like HIT/BHT state; verify rendered tile before tagging despite nearby {dominant_visual} context."
    if cliff >= 0.35:
        return "inspect_cliff_or_drop", "cliff", "Nearby context is cliff-heavy."
    if passability == "blocked":
        if tree >= max(building, cliff, land):
            return "inspect_blocking_tree", "tree", "Blocked tile with tree-heavy neighborhood."
        if building >= max(tree, cliff, land):
            return "inspect_structure", "building", "Blocked tile with structure-heavy neighborhood."
        return "inspect_blocked_decor", "decor", "Blocked tile without a decisive neighboring class."
    if dominant_visual in ("land", "decor", "tree", "building", "cliff", "water"):
        return "inspect_and_tag", dominant_visual, f"Neighbor majority is {dominant_visual}; verify rendered tile before tagging."
    return "inspect_manually", "other", "No decisive semantic or neighborhood signal."


def aggregate_tile(
    variant: str,
    tile_id: int,
    occurrences: list[dict],
    semantics,
    max_examples: int,
    crop_dir: Path,
    render_dir: Path,
    tile_root: Path,
    root: Path,
) -> dict:
    hit = semantics.hit(tile_id)
    swap_target = semantics.swap_target(tile_id)
    tile_refs = [dict(ref) for ref in tilegroup_references(tile_id)]
    tile_path = tile_image_path(variant, tile_id, tile_root)
    visual_context = {1: Counter(), 2: Counter(), 4: Counter()}
    pass_context = {1: Counter(), 2: Counter(), 4: Counter()}
    neighbor_tiles: Counter[int] = Counter()
    maps: Counter[str] = Counter()
    nearest: dict[str, list[int]] = defaultdict(list)

    examples = []
    per_map_examples: Counter[str] = Counter()
    for occ in occurrences:
        maps[occ["map"]] += 1
        for radius, context in occ["contexts"].items():
            visual_context[int(radius)].update(context["visualCounts"])
            pass_context[int(radius)].update(context["passabilityCounts"])
            if int(radius) == 2:
                for item in context["topTileIds"]:
                    neighbor_tiles[int(item["id"])] += int(item["count"])
        for group, distance in occ["nearest"].items():
            if distance is not None:
                nearest[group].append(int(distance))
        if len(examples) < max_examples and per_map_examples[occ["map"]] < 2:
            example = {
                "map": occ["map"],
                "tile": [occ["x"], occ["y"]],
                "nearest": occ["nearest"],
                "contextRadius2": occ["contexts"][2],
                "exactWindow5": occ["window5"],
            }
            render_path = render_dir / f"{Path(occ['map']).stem}.tiles.png"
            crop_path = crop_cell(
                render_path,
                occ["world"],
                crop_dir / variant / f"Tile{tile_id:03d}" / f"{Path(occ['map']).stem}_{occ['x']:02d}_{occ['y']:02d}.png",
                occ["x"],
                occ["y"],
                pad=4,
            )
            if crop_path:
                example["crop"] = rel(crop_path, root)
            examples.append(example)
            per_map_examples[occ["map"]] += 1

    total = len(occurrences)
    neighbor_context = {}
    for radius in (1, 2, 4):
        cell_count = sum(visual_context[radius].values())
        neighbor_context[str(radius)] = {
            "cellCount": int(cell_count),
            "visualCounts": {key: int(value) for key, value in sorted(visual_context[radius].items())},
            "visualFractions": count_fractions(visual_context[radius], cell_count),
            "passabilityCounts": {key: int(value) for key, value in sorted(pass_context[radius].items())},
            "passabilityFractions": count_fractions(pass_context[radius], cell_count),
        }

    out = {
        "id": int(tile_id),
        "count": int(total),
        "visualSource": semantics.visual_source(tile_id),
        "hit": hit.hex if hit else None,
        "center": hit.center_name if hit else None,
        "passabilityClass": hit.passability_class if hit else "unknown",
        "engineWalkable": hit.engine_walkable if hit else True,
        "dryPassable": hit.dry_passable if hit else True,
        "featureMix": {
            FEATURE_NAMES.get(int(feature), str(feature)): int(value)
            for feature, value in sorted((hit.feature_counts if hit else {}).items())
        },
        "maps": [{"map": key, "count": int(value)} for key, value in maps.most_common()],
        "tileGroupReferences": tile_refs,
        "neighborContext": neighbor_context,
        "topNeighborTileIds": top_counter(neighbor_tiles, 20),
        "nearestKeyPoints": {group: range_summary(values, 2) for group, values in sorted(nearest.items())},
        "tileImage": rel(tile_path, root) if tile_path else None,
        "examples": examples,
    }

    if swap_target is not None:
        target_hit = semantics.hit(swap_target)
        out["swapTarget"] = {
            "id": int(swap_target),
            "visualClass": semantics.visual_class(swap_target),
            "visualSource": semantics.visual_source(swap_target),
            "hit": target_hit.hex if target_hit else None,
            "center": target_hit.center_name if target_hit else None,
            "passabilityClass": target_hit.passability_class if target_hit else "unknown",
            "engineWalkable": target_hit.engine_walkable if target_hit else True,
            "dryPassable": target_hit.dry_passable if target_hit else True,
        }

    action, candidate, reason = classify_candidate(out)
    out["recommendation"] = {
        "action": action,
        "candidateVisualClass": candidate,
        "reason": reason,
    }
    sheet = make_contact_sheet(out, root, crop_dir / variant / f"Tile{tile_id:03d}" / f"Tile{tile_id:03d}_contact.png")
    if sheet:
        out["contactSheet"] = rel(sheet, root)
    return out


def target_tile_ids(style_audit: dict, variants: set[str], top: int) -> dict[str, list[int]]:
    out = {}
    for variant in sorted(variants):
        items = style_audit.get("summary", {}).get("byTerrainVariant", {}).get(variant, {}).get("topUnknownTiles", [])
        out[variant] = [int(item["id"]) for item in items[:top]]
    return out


def build_audit(args) -> dict:
    root = repo_root()
    style_audit = json.loads(args.style_audit.read_text(encoding="utf-8"))
    variants = parse_variants(args.variants)
    targets = target_tile_ids(style_audit, variants, args.top)
    map_audits = {item["map"]: item for item in style_audit.get("maps", [])}
    occurrences: dict[str, dict[int, list[dict]]] = {
        variant: {tile_id: [] for tile_id in tile_ids}
        for variant, tile_ids in targets.items()
    }

    for path in sorted(args.data_dir.glob("mapm*.map")):
        world = load_map(path)
        if not world:
            continue
        variant = terrain_variant(world)
        if variant not in targets:
            continue
        wanted = set(targets[variant])
        if not wanted:
            continue
        semantics = build_semantics(world["prefix"], world.get("sub_variant") or "sub0")
        ids = tile_id_grid(world)
        map_audit = map_audits.get(path.name, {})
        keypoints = keypoints_by_group(map_audit)
        for y, row in enumerate(ids):
            for x, tile_id in enumerate(row):
                if tile_id not in wanted:
                    continue
                point = (x, y)
                occurrences[variant][tile_id].append({
                    "map": path.name,
                    "x": x,
                    "y": y,
                    "world": world,
                    "contexts": {
                        radius: context_counts(ids, semantics, x, y, radius)
                        for radius in (1, 2, 4)
                    },
                    "window5": exact_window(ids, semantics, x, y, 2),
                    "nearest": {
                        group: nearest_distance(point, points)
                        for group, points in keypoints.items()
                    },
                })

    by_variant = {}
    for variant, tile_ids in targets.items():
        prefix, sub = variant.split("_", 1)
        semantics = build_semantics(prefix, sub)
        tiles = []
        for tile_id in tile_ids:
            tiles.append(aggregate_tile(
                variant,
                tile_id,
                occurrences[variant].get(tile_id, []),
                semantics,
                args.max_examples,
                args.crop_dir,
                args.render_dir,
                args.tile_root,
                root,
            ))
        by_variant[variant] = {
            "unknownCellFraction": style_audit.get("summary", {}).get("byTerrainVariant", {}).get(variant, {}).get("unknownCellFraction"),
            "targetTileIds": tile_ids,
            "tiles": tiles,
        }

    return {
        "schema": 1,
        "scope": {
            "styleAudit": rel(args.style_audit, root),
            "dataDir": rel(args.data_dir, root),
            "renderDir": rel(args.render_dir, root),
            "tileRoot": rel(args.tile_root, root),
            "cropDir": rel(args.crop_dir, root),
            "variants": sorted(variants),
            "topUnknownTilesPerVariant": args.top,
            "maxExamplesPerTile": args.max_examples,
        },
        "summary": {
            "byTerrainVariant": by_variant,
        },
    }


def render_markdown(audit: dict) -> str:
    lines = [
        "# Unknown Tile Context Audit",
        "",
        "This report supports Random Map Quality task `3q`: inspect high-impact unknown visual tiles by rendered context before adding classifications. It does not change tile semantics.",
        "",
    ]
    rows = [["Variant", "Tile", "Count", "Pass", "Candidate", "Action", "Context", "Refs", "Sheet"]]
    for variant, info in sorted(audit["summary"]["byTerrainVariant"].items()):
        for tile in info.get("tiles", []):
            radius2 = tile.get("neighborContext", {}).get("2", {})
            visuals = radius2.get("visualFractions", {})
            top_visuals = ", ".join(
                f"{key}:{value * 100:.0f}%"
                for key, value in sorted(visuals.items(), key=lambda item: -item[1])[:3]
            )
            refs = ", ".join(
                f"{ref.get('set', '').replace('/Amiga_', '/')}:{ref.get('group')}"
                for ref in tile.get("tileGroupReferences", [])[:2]
            )
            sheet = tile.get("contactSheet") or ""
            rows.append([
                variant,
                tile.get("id"),
                tile.get("count"),
                tile.get("passabilityClass"),
                tile.get("recommendation", {}).get("candidateVisualClass"),
                tile.get("recommendation", {}).get("action"),
                top_visuals or "none",
                refs or "none",
                sheet,
            ])
    lines.append(markdown_table(rows))

    for variant, info in sorted(audit["summary"]["byTerrainVariant"].items()):
        lines.extend(["", f"## {variant}", ""])
        for tile in info.get("tiles", []):
            rec = tile.get("recommendation", {})
            lines.append(
                f"- Tile `{tile.get('id'):03d}`: {tile.get('count')} cells; "
                f"{tile.get('passabilityClass')}; candidate `{rec.get('candidateVisualClass')}`; "
                f"{rec.get('action')}. {rec.get('reason')}"
            )
            if tile.get("swapTarget"):
                target = tile["swapTarget"]
                lines.append(
                    f"  - SWP: `{tile.get('id'):03d}->{target.get('id'):03d}` "
                    f"target `{target.get('passabilityClass')}` / `{target.get('visualClass')}`."
                )
            if tile.get("maps"):
                maps = ", ".join(f"{item['map']}:{item['count']}" for item in tile["maps"][:5])
                lines.append(f"  - Maps: {maps}")
            if tile.get("contactSheet"):
                lines.append(f"  - Contact sheet: `{tile['contactSheet']}`")

    lines.append("")
    return "\n".join(lines)


def write_outputs(audit: dict, out_path: Path | None, markdown_path: Path | None) -> None:
    if out_path:
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    if markdown_path:
        markdown_path.parent.mkdir(parents=True, exist_ok=True)
        markdown_path.write_text(render_markdown(audit), encoding="utf-8")


def main() -> int:
    root = repo_root()
    parser = argparse.ArgumentParser()
    parser.add_argument("--style-audit", type=Path, default=root / "Documentation" / "OriginalMapStyleAudit.json")
    parser.add_argument("--data-dir", type=Path, default=root / "Run" / "Data" / "Amiga")
    parser.add_argument("--render-dir", type=Path, default=root / "MapDumps" / "Amiga")
    parser.add_argument("--tile-root", type=Path, default=root / "MapDumps" / "Terrain_AmigaRetail")
    parser.add_argument("--crop-dir", type=Path, default=root / "MapDumps" / "UnknownTileContexts")
    parser.add_argument("--variants", help="Comma-separated variants, default: jun_sub0,jun_sub1,ice_sub0")
    parser.add_argument("--top", type=int, default=12)
    parser.add_argument("--max-examples", type=int, default=6)
    parser.add_argument("--out", type=Path, default=root / "Documentation" / "UnknownTileContextAudit.json")
    parser.add_argument("--markdown", type=Path, default=root / "Documentation" / "UnknownTileContextAudit.md")
    args = parser.parse_args()

    audit = build_audit(args)
    write_outputs(audit, args.out, args.markdown)

    print("unknown tile context audit")
    for variant, info in sorted(audit["summary"]["byTerrainVariant"].items()):
        tiles = info.get("tiles", [])
        total = sum(int(tile.get("count", 0)) for tile in tiles)
        actions = Counter(tile.get("recommendation", {}).get("action", "unknown") for tile in tiles)
        print(f"  {variant}: tiles={len(tiles)} cells={total} actions={dict(actions)}")
    print(f"wrote {args.out}")
    print(f"wrote {args.markdown}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
