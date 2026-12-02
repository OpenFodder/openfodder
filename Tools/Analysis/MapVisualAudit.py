"""Audit saved CF1 terrain joins; reads generated edge tables as data, never runs JS."""
from __future__ import annotations

import argparse
from collections import Counter, deque
from dataclasses import dataclass
from functools import lru_cache
from html import escape
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map, repo_root
from tile_semantics import find_balanced, groups_for, iter_ints
from IceVisualAudit import audit_ice


@dataclass(frozen=True)
class Edge:
    center: str
    edges: dict[str, str]


# A small, process-local cache keeps repeated audits from rereading the shipped
# corpus.  Values are deliberately bounded: corpus membership is evidence, not
# a second complete map dump.
_AUTHORED_EVIDENCE: dict[tuple[str, str], dict[tuple[str, str, str, int, int], list[dict]]] = {}
_EVIDENCE_PER_JOIN = 3

# Bridge art is not consistently classified by the terrain edge catalog.
# Resolve its footprint from semantic stamps so decks cannot count as grass.
@lru_cache(maxsize=None)
def _jungle_bridge_tiles(variant: str) -> frozenset[int]:
    for group in groups_for("jun", variant):
        if str(group.get("name", "")).lower() == "bridge":
            return frozenset(iter_ints(group.get("stamps", [])))
    return frozenset()


def _canonical_corpus_paths() -> list[Path]:
    """Return the explicitly shipped CF1 corpus, never generated map output."""
    root = repo_root() / "Run" / "Data" / "Amiga"
    return sorted((p for p in root.glob("mapm*.map")
                   if re.fullmatch(r"mapm\d+\.map", p.name)), key=lambda p: p.name)


def load_authored_evidence(prefix: str, variant: str) -> dict:
    """Index exact directed joins from the trusted shipped-map corpus.

    The key includes atlas identity and direction.  Thus a reversed join or a
    same-numbered tile from the other jungle sub-atlas cannot whitelist a join.
    Missing/unreadable corpus files fail safe to an empty index.
    """
    cache_key = (prefix, variant)
    if cache_key in _AUTHORED_EVIDENCE:
        return _AUTHORED_EVIDENCE[cache_key]
    evidence: dict[tuple[str, str, str, int, int], list[dict]] = {}
    for path in _canonical_corpus_paths():
        try:
            world = load_map(path)
        except (OSError, ValueError):
            continue
        if not world or world.get("prefix") != prefix or world.get("sub_variant") != variant:
            continue
        tiles = [[tile & 0x1FF for tile in row] for row in world["tiles"]]
        for y in range(world["height"]):
            for x in range(world["width"]):
                for dx, dy, direction in ((1, 0, "E"), (0, 1, "S")):
                    nx, ny = x + dx, y + dy
                    if nx >= world["width"] or ny >= world["height"]:
                        continue
                    key = (prefix, variant, direction, tiles[y][x], tiles[ny][nx])
                    samples = evidence.setdefault(key, [])
                    if len(samples) < _EVIDENCE_PER_JOIN:
                        samples.append({
                            "map": path.name,
                            "x": x,
                            "y": y,
                            "neighbour": [nx, ny],
                            "tiles": [tiles[y][x], tiles[ny][nx]],
                            "direction": direction,
                        })
    _AUTHORED_EVIDENCE[cache_key] = evidence
    return evidence


def _join_key(prefix: str, variant: str, direction: str, tiles: list[list[int]],
              x: int, y: int, nx: int, ny: int) -> tuple[str, str, str, int, int]:
    return (prefix, variant, direction, tiles[y][x] & 0x1FF, tiles[ny][nx] & 0x1FF)


@lru_cache(maxsize=None)
def load_catalog(prefix: str, variant: str) -> dict[int, Edge]:
    if prefix not in ("jun", "ice") or variant not in ("sub0", "sub1"):
        return {}
    if prefix == "ice" and variant != "sub0":
        return {}
    name = "Jungle" if prefix == "jun" else "Ice"
    path = repo_root() / f"Run/Scripts/MapGen/Terrain/Smoothing/Data/{name}TileEdges.js"
    text = path.read_text(encoding="utf-8-sig")
    if prefix == "jun":
        match = re.search(rf"\b{variant}\s*:", text)
        if not match:
            raise ValueError(f"Missing {variant} edge table")
        bounds = find_balanced(text, text.index("{", match.end()), "{", "}")
        if not bounds:
            raise ValueError("Malformed edge table")
        text = text[bounds[0]:bounds[1]]
    records = {}
    # Generated records contain literal 16-pixel material strips. Do not
    # infer a material from RGB colour or execute the surrounding JS object.
    pattern = r'"(\d+)"\s*:\s*\{\s*center:\s*"(\w+)"[^\n]*?\bedges:\s*\{([^}]+)\}'
    for tile, center, body in re.findall(pattern, text):
        edges = dict(re.findall(r'([NESW]):\s*"([^"\n]+)"', body))
        if set(edges) == set("NESW") and all(len(s) == 16 for s in edges.values()):
            record = Edge(center, edges)
            tid = int(tile)
            if tid in records and records[tid] != record:
                raise ValueError(f"Conflicting edge records for tile {tid}")
            records[tid] = record
    if not records:
        raise ValueError(f"No literal edge records in {path}")
    if prefix == "jun":
        # Shared base grass is absent from the subvariant shoreline table.
        for group in groups_for(prefix, variant):
            if group.get("name") == "Grass":
                for tid in iter_ints(group.get("stamps", [])):
                    records.setdefault(tid, Edge("darkgrass", {d: "G" * 16 for d in "NESW"}))
    return records


def mismatch(a: str, b: str, prefix: str) -> int:
    # Light/dark grass variation is not a shoreline defect. Unknown pixels
    # are deliberately ignored; ice S (snow) and jungle S (sand) stay distinct.
    def material(ch):
        return "G" if prefix == "jun" and ch == "L" else ch
    return sum(x != y for ca, cb in zip(a, b)
               if ca != "." and cb != "."
               for x, y in [(material(ca), material(cb))])


def audit_world(world: dict, catalog: dict[int, Edge], profile: str = "", evidence: dict | None = None) -> dict:
    tiles = world["tiles"]
    width, height = world["width"], world["height"]
    records = [[catalog.get(t & 0x1FF) for t in row] for row in tiles]
    findings = []
    checked = skipped = 0
    for y in range(height):
        for x in range(width):
            a = records[y][x]
            for dx, dy, side, opposite in ((1, 0, "E", "W"), (0, 1, "S", "N")):
                nx, ny = x + dx, y + dy
                if nx >= width or ny >= height:
                    continue
                b = records[ny][nx]
                if a is None or b is None:
                    skipped += 1
                    continue
                checked += 1
                count = mismatch(a.edges[side], b.edges[opposite], world["prefix"])
                if count >= 8:
                    samples = (evidence or {}).get(_join_key(world["prefix"], world.get("sub_variant", ""),
                                                           side, tiles, x, y, nx, ny), [])
                    findings.append(dict(rule="shoreline_edge_mismatch", severity="review", x=x, y=y,
                        neighbour=[nx, ny], tiles=[tiles[y][x] & 0x1FF, tiles[ny][nx] & 0x1FF],
                        direction=side, mismatchPixels=count,
                        classification="observed_in_corpus" if samples else "unexpected",
                        evidence=samples[:_EVIDENCE_PER_JOIN]))

            if world["prefix"] == "jun" and a and a.center in ("darkgrass", "lightgrass"):
                def center(nx, ny):
                    if 0 <= nx < width and 0 <= ny < height and records[ny][nx]:
                        return records[ny][nx].center
                    return None
                west, east = center(x-1,y), center(x+1,y)
                north, south = center(x,y-1), center(x,y+1)
                if ((west == east == "sand" and "water" in (north, south)) or
                    (north == south == "sand" and "water" in (west, east))):
                    findings.append(dict(rule="sand_band_gap", severity="review", x=x, y=y,
                                         tiles=[tiles[y][x] & 0x1FF]))

    # Find bare water corners near bridges without confusing deck art with grass.
    # Two direct grass joins keep this advisory focused on missing corner tiles;
    # ordinary shoreline transitions and single bank contacts are ignored.
    if world["prefix"] == "jun":
        bridge_water = {}
        bridge_tiles = _jungle_bridge_tiles(world.get("sub_variant", ""))
        for y in range(height):
            for x in range(width):
                if (tiles[y][x] & 0x1FF) not in bridge_tiles:
                    continue
                for dx, dy in ((-2, -2), (-1, -2), (0, -2), (1, -2), (2, -2),
                               (-2, -1), (-1, -1), (0, -1), (1, -1), (2, -1),
                               (-2, 0), (-1, 0), (1, 0), (2, 0),
                               (-2, 1), (-1, 1), (0, 1), (1, 1), (2, 1),
                               (-2, 2), (-1, 2), (0, 2), (1, 2), (2, 2)):
                    wx, wy = x + dx, y + dy
                    if not (0 <= wx < width and 0 <= wy < height):
                        continue
                    water_record = records[wy][wx]
                    if (not water_record or water_record.center != "water" or
                            not all(edge == "W" * 16
                                    for edge in water_record.edges.values())):
                        continue
                    grass_touches = 0
                    for gx, gy, side, opposite in ((wx - 1, wy, "W", "E"), (wx + 1, wy, "E", "W"),
                                                   (wx, wy - 1, "N", "S"), (wx, wy + 1, "S", "N")):
                        if not (0 <= gx < width and 0 <= gy < height):
                            continue
                        grass_record = records[gy][gx]
                        if (grass_record and (tiles[gy][gx] & 0x1FF) not in bridge_tiles and
                                grass_record.center in ("darkgrass", "lightgrass") and
                                mismatch(water_record.edges[side], grass_record.edges[opposite],
                                         world["prefix"]) >= 8):
                            grass_touches += 1
                    if grass_touches >= 2:
                        bridge_water.setdefault((wx, wy), (x, y))
        for (wx, wy), (bx, by) in sorted(bridge_water.items()):
            findings.append(dict(rule="bridge_water_edge_gap", severity="review",
                                 x=wx, y=wy, bridge=[bx, by],
                                 tiles=[tiles[wy][wx] & 0x1FF,
                                        tiles[by][bx] & 0x1FF]))

    # Catch small unblended grass pads in water, including a ford protruding
    # from a sandy bank. Transition tiles do not count as pure grass.
    pure = {(x, y) for y in range(height) for x in range(width)
            if records[y][x] and records[y][x].center in ("darkgrass", "lightgrass")
            and set("".join(records[y][x].edges.values())) <= set("GL.")}
    seen = set()
    for origin in sorted(pure, key=lambda p: (p[1], p[0])):
        if origin in seen:
            continue
        queue = deque([origin])
        seen.add(origin)
        component = []
        boundary = water = raw_joins = 0
        touches_edge = False
        while queue:
            x, y = queue.popleft()
            component.append((x, y))
            for dx, dy, side, opposite in ((1,0,"E","W"), (-1,0,"W","E"), (0,1,"S","N"), (0,-1,"N","S")):
                p = (x + dx, y + dy)
                if p in pure:
                    if p not in seen:
                        seen.add(p)
                        queue.append(p)
                    continue
                boundary += 1
                nx, ny = p
                if not (0 <= nx < width and 0 <= ny < height):
                    touches_edge = True
                    continue
                other = records[ny][nx]
                if other and other.center == "water":
                    water += 1
                    if mismatch(records[y][x].edges[side], other.edges[opposite], world["prefix"]) >= 8:
                        raw_joins += 1
        if len(component) <= 32 and not touches_edge and boundary and water / boundary >= .75 and raw_joins:
            findings.append(dict(rule="dry_patch_in_water", severity="review", x=origin[0], y=origin[1],
                cells=len(component), bounds=[min(p[0] for p in component), min(p[1] for p in component),
                                             max(p[0] for p in component), max(p[1] for p in component)]))
    sand = sum(r is not None and r.center == "sand" for row in records for r in row)
    if profile == "grammar_beach" and world["prefix"] == "jun" and not sand:
        findings.append(dict(rule="missing_beach_sand", severity="error", x=0, y=0))
    findings.extend(audit_ice(world, catalog))
    return dict(findings=findings, counts=dict(Counter(f["rule"] for f in findings)),
                joinClassifications=dict(Counter(f["classification"] for f in findings if "classification" in f)),
                checkedPairs=checked, skippedPairs=skipped, sandTiles=sand,
                knownTiles=sum(r is not None for row in records for r in row), totalTiles=width*height)


def audit_map(path: Path) -> dict:
    world = load_map(path)
    if not world or not world["width"] or not world["height"]:
        raise ValueError(f"Invalid or unsupported CF1 map: {path}")
    profile = ""
    metadata = path.with_suffix(".mapgen.json")
    if metadata.is_file():
        profile = json.loads(metadata.read_text(encoding="utf-8-sig")).get("context", {}).get("profile", "")
    catalog = load_catalog(world["prefix"], world["sub_variant"])
    if not catalog:
        raise ValueError(f"No visual edge catalog for {world['prefix']}/{world['sub_variant']}")
    result = audit_world(world, catalog, profile, load_authored_evidence(world["prefix"], world["sub_variant"]))
    result.update(map=str(path.resolve()), profile=profile, width=world["width"], height=world["height"],
                  tileset=f"{world['base']}/{world['sub']}")
    return result


def _finding_order(findings: list[dict]) -> list[dict]:
    """Keep errors first, then preserve the existing deterministic listing order."""
    return sorted(findings, key=lambda f: f["severity"] != "error")


def group_findings(results: list[dict], sample_limit: int = 3) -> dict:
    """Group repeated visual findings without discarding the per-map audit.

    Tile IDs are masked here as a final guard because grouping is also useful
    to callers that construct synthetic findings directly.
    """
    grouped = {}
    for map_index, result in enumerate(results):
        ordered = _finding_order(result.get("findings", []))
        anchors = {id(finding): f"finding-{map_index}-{index}"
                   for index, finding in enumerate(ordered[:200])}
        for finding in result.get("findings", []):
            tiles = finding.get("tiles")
            masked_tiles = ([int(tile_id) & 0x1FF for tile_id in tiles]
                            if isinstance(tiles, list) else None)
            key = (
                result.get("tileset", ""),
                finding.get("rule", ""),
                finding.get("severity", "review"),
                finding.get("classification", "review"),
                finding.get("direction"),
                tuple(masked_tiles) if masked_tiles is not None else None,
            )
            group = grouped.setdefault(key, {
                "atlas": result.get("tileset", ""),
                "rule": finding.get("rule", ""),
                "severity": finding.get("severity", "review"),
                "classification": finding.get("classification", "review"),
                "direction": finding.get("direction"),
                "tiles": masked_tiles,
                "count": 0,
                "maps": set(),
                "corpusEvidence": [],
                "occurrences": [],
            })
            group["count"] += 1
            map_path = str(Path(result.get("map", f"map-{map_index}")).resolve())
            map_name = Path(map_path).name
            group["maps"].add(map_path)
            occurrence = {
                "map": map_name,
                "mapPath": map_path,
                "x": finding.get("x"),
                "y": finding.get("y"),
            }
            if finding.get("neighbour") is not None:
                occurrence["neighbour"] = finding["neighbour"]
            if finding.get("direction") is not None:
                occurrence["direction"] = finding["direction"]
            anchor = anchors.get(id(finding))
            if anchor is not None:
                occurrence["finding"] = anchor
            group["occurrences"].append(occurrence)
            for evidence in finding.get("evidence", []):
                if evidence not in group["corpusEvidence"] and len(group["corpusEvidence"]) < 3:
                    group["corpusEvidence"].append(evidence)

    output = []
    for group in grouped.values():
        occurrences = sorted(group.pop("occurrences"), key=lambda occurrence: (
            occurrence["mapPath"], occurrence.get("y", -1), occurrence.get("x", -1),
            occurrence.get("direction", "")))
        group["maps"] = [{"path": path, "name": Path(path).name}
                          for path in sorted(group["maps"])]
        group["samples"] = occurrences[:max(0, sample_limit)]
        output.append(group)

    def group_sort_key(group):
        return (
            group["severity"] != "error",
            group["classification"] != "unexpected",
            -group["count"],
            group["atlas"], group["rule"], group["classification"],
            group.get("direction") or "", tuple(group["tiles"] or ()),
        )

    output.sort(key=group_sort_key)
    return {"groups": output, "groupCount": len(output),
            "findingCount": sum(group["count"] for group in output)}


def _group_overview_html(group_report: dict, output: Path) -> str:
    rows = []
    for index, group in enumerate(group_report["groups"]):
        samples = []
        for sample in group["samples"]:
            target = sample.get("finding")
            map_name = sample["map"]
            crop = output / "crops" / f'{Path(sample["mapPath"]).stem}_{sample["x"]}_{sample["y"]}.png'
            crop_link = ""
            if crop.is_file():
                href = escape(quote(crop.relative_to(output).as_posix()), quote=True)
                crop_link = f' <a href="{href}">crop</a>'
            if target:
                link = f'<a href="#{target}">{escape(map_name)}</a>'
            else:
                link = escape(map_name)
            samples.append(f'{link} ({sample.get("x")}, {sample.get("y")}){crop_link}')
        rows.append(
            f'<tr id="group-{index}"><td>{escape(group["rule"])}</td>'
            f'<td>{escape(group["severity"])}</td>'
            f'<td>{escape(group["classification"])}</td>'
            f'<td>{escape(group["atlas"])}</td>'
            f'<td>{escape(str(group.get("direction") or ""))}</td>'
            f'<td>{escape(str(group.get("tiles") or ""))}</td>'
            f'<td>{group["count"]}</td><td>{escape(", ".join(m["name"] for m in group["maps"]))}</td>'
            f'<td>{"yes" if group["corpusEvidence"] else "no"}</td>'
            f'<td>{"; ".join(samples)}</td></tr>')
    return ('<section id="groups"><h2>Grouped findings</h2>'
            f'<p>{group_report["groupCount"]} groups covering '
            f'{group_report["findingCount"]} findings. Groups retain atlas, '
            'direction, severity, classification, and ordered tile IDs.</p>'
            '<table><tr><th>Rule</th><th>Severity</th><th>Classification</th>'
            '<th>Atlas</th><th>Direction</th><th>Tile IDs</th><th>Count</th>'
            '<th>Maps</th><th>Corpus evidence</th><th>Representative occurrences</th></tr>'
            + ''.join(rows) + '</table></section>')


def write_report(results: list[dict], output: Path) -> None:
    output.mkdir(parents=True, exist_ok=True)
    (output / "audit.json").write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    group_report = group_findings(results)
    (output / "audit-groups.json").write_text(
        json.dumps(group_report, indent=2) + "\n", encoding="utf-8")
    sections = []
    for r in results:
        rows = []
        marks = []
        index = len(sections)
        ordered = _finding_order(r["findings"])
        for number, f in enumerate(ordered[:200]):
            target = f"finding-{index}-{number}"
            classification = f.get("classification", "review")
            sources = "; ".join(f'{s["map"]} ({s["x"]}, {s["y"]}) {s["direction"]}'
                                for s in f.get("evidence", []))
            crop = output / "crops" / f'{Path(r["map"]).stem}_{f["x"]}_{f["y"]}.png'
            crop_link = (f'<br><a href="{escape(quote(crop.relative_to(output).as_posix()), quote=True)}">Close-up</a>'
                         if crop.is_file() else "")
            rows.append(f'<tr id="{target}"><td>{escape(f["rule"])}{crop_link}</td><td>{escape(f["severity"])}</td><td>{f["x"]}, {f["y"]}</td>'
                        f'<td>{escape(str(f.get("tiles", "")))}</td><td>{escape(str(f.get("mismatchPixels", "")))}</td>'
                        f'<td>{escape(classification)}<br>{escape(sources)}</td></tr>')
            marks.append(f'<a href="#{target}"><rect class="{classification}" x="{f["x"]}" y="{f["y"]}" width="1" height="1">'
                         f'<title>{escape(f["rule"])} at {f["x"]}, {f["y"]}</title></rect></a>')
        png = Path(r["map"]).with_suffix(".png")
        preview = ""
        if png.is_file():
            src = escape(quote(Path(os.path.relpath(png, output.resolve())).as_posix(), safe="/"), quote=True)
            preview = (f'<details><summary>Show marked preview (click a marked tile for its finding)</summary>'
                f'<p><a href="{src}">Open full PNG</a></p><svg viewBox="0 0 {r["width"]} {r["height"]}" '
                f'role="img" aria-label="Map with suspected visual joins marked">'
                f'<image href="{src}" width="{r["width"]}" height="{r["height"]}"/>'
                + ''.join(marks) + '</svg></details>')
        errors = sum(f["severity"] == "error" for f in r["findings"])
        sections.append(f'<section id="map-{index}"><h2>{escape(Path(r["map"]).name)}</h2><p>{escape(r["tileset"])} · '
            f'{r["knownTiles"]}/{r["totalTiles"]} tiles have edge data · '
            f'{r["checkedPairs"]} joins checked · {errors} errors · {len(r["findings"]) - errors} review findings · '
            f'{r.get("joinClassifications", {}).get("observed_in_corpus", 0)} joins observed in shipped maps</p>'
            + preview +
            '<table><tr><th>Rule</th><th>Severity</th><th>Tile x, y</th><th>Tile IDs</th><th>Mismatched pixels</th><th>Corpus evidence</th></tr>'
            + ''.join(rows) + '</table></section>')
    html = ('<!doctype html><html lang="en"><meta charset="utf-8"><title>Map visual audit</title>'
        '<style>body{font:16px system-ui;max-width:1100px;margin:2rem auto;padding:0 1rem;background:#171c22;color:#eee}'
        'table{border-collapse:collapse;width:100%}td,th{padding:.4rem;text-align:left;border-bottom:1px solid #444}'
        'section{margin:2rem 0}svg{width:100%;image-rendering:pixelated}rect{fill:#f4433640;stroke:#ff5146;stroke-width:.1}'
        'rect.observed_in_corpus{fill:#5588ff30;stroke:#79a7ff}'
        'tr:target{background:#603a20}a{color:#9cf}summary{cursor:pointer}</style><h1>Map visual audit</h1>'
        '<p>Ground, sand and water edge review, plus checks for missing ice shore aprons and unsupported canopy strips. '
        'Other tree shapes, buildings, cliffs and unknown tiles are not certified. '
        'A mismatch is a review candidate, not proof of a broken map: authored atlas joins can differ. '
        'Each edge uses a 16-pixel material strip; eight or more mismatches are listed. '
        'Blue joins occur in shipped CF1 maps with the same atlas and direction; this is evidence, not proof '
        'that their surrounding context is valid. Red joins need review. Missing corpus evidence stays unexpected. '
        'Up to 200 findings per map appear here; audit.json contains all findings. '
        'Repeated findings are summarized in <a href="audit-groups.json">audit-groups.json</a> '
        'and the grouped overview below.</p>' + _group_overview_html(group_report, output) +
        ''.join(sections) + '</html>')
    (output / "audit.html").write_text(html, encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("maps", nargs="+", type=Path)
    parser.add_argument("--output-dir", type=Path, default=Path("MapDumps/VisualAudit"))
    parser.add_argument("--strict", action="store_true", help="Fail on definite errors; review warnings remain nonfatal")
    args = parser.parse_args()
    try:
        results = [audit_map(p) for p in args.maps]
        write_report(results, args.output_dir)
    except (ValueError, OSError, KeyError) as error:
        parser.exit(2, f"Visual audit failed: {error}\n")
    print(f"Audited {len(results)} maps; {sum(len(r['findings']) for r in results)} findings. {args.output_dir / 'audit.html'}")
    return int(args.strict and any(f["severity"] == "error" for r in results for f in r["findings"]))


if __name__ == "__main__":
    raise SystemExit(main())
