"""Extract compact, complete tree silhouettes from shipped Amiga maps.

Reader only: connected visual tree masks become shape data. No terrain tile
art, map, or generated runtime output is modified by the extractor itself.
"""
from __future__ import annotations

import json
import math
import sys
from collections import deque
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools" / "Lib"))
from cf1_loader import load_map  # noqa: E402
from tile_classes import build_classifier  # noqa: E402

MIN_WIDTH = 5
MAX_WIDTH = 22
MIN_HEIGHT = 5
MAX_HEIGHT = 22
MIN_AREA = 30
MAX_AREA = 240
TARGET = 20
ICE_TARGET = 8


def components(path: Path) -> list[dict]:
    world = load_map(path)
    if not world or world["prefix"] not in {"ice", "jun"}:
        return []
    if world["sub_variant"] != "sub0":
        return []
    classify = build_classifier(world["prefix"], world["sub_variant"] or "sub0")
    grid = [[classify(tile & 0x1FF) for tile in row] for row in world["tiles"]]
    height, width = world["height"], world["width"]
    seen: set[tuple[int, int]] = set()
    found = []
    for sy in range(height):
        for sx in range(width):
            if grid[sy][sx] != "tree" or (sx, sy) in seen:
                continue
            queue = deque([(sx, sy)])
            seen.add((sx, sy))
            cells = []
            while queue:
                x, y = queue.popleft()
                cells.append((x, y))
                for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                    if (0 <= nx < width and 0 <= ny < height and
                            grid[ny][nx] == "tree" and (nx, ny) not in seen):
                        seen.add((nx, ny))
                        queue.append((nx, ny))
            xs = [x for x, _ in cells]
            ys = [y for _, y in cells]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)
            box_w, box_h, area = max_x - min_x + 1, max_y - min_y + 1, len(cells)
            if (min_x == 0 or min_y == 0 or max_x == width - 1 or max_y == height - 1 or
                    not MIN_WIDTH <= box_w <= MAX_WIDTH or
                    not MIN_HEIGHT <= box_h <= MAX_HEIGHT or
                    not MIN_AREA <= area <= MAX_AREA):
                continue
            cell_set = set(cells)
            rows = ["".join("1" if (x, y) in cell_set else "0"
                           for x in range(min_x, max_x + 1))
                    for y in range(min_y, max_y + 1)]
            found.append({"source": "ice" if world["prefix"] == "ice" else "jungle",
                          "map": path.name, "x": min_x, "y": min_y,
                          "width": box_w, "height": box_h, "area": area,
                          "rows": rows})
    return found


def variants(rows: list[str]) -> list[tuple[str, ...]]:
    cells = {(x, y) for y, row in enumerate(rows) for x, bit in enumerate(row) if bit == "1"}
    output = []
    for flip in (False, True):
        current = {(len(rows[0]) - 1 - x if flip else x, y) for x, y in cells}
        for _ in range(4):
            max_x = max(x for x, _ in current)
            rotated = {(y, max_x - x) for x, y in current}
            current = rotated
            width = max(x for x, _ in current) + 1
            height = max(y for _, y in current) + 1
            output.append(tuple("".join("1" if (x, y) in current else "0"
                                       for x in range(width)) for y in range(height)))
    return output


def canonical(rows: list[str]) -> tuple[str, ...]:
    return min(variants(rows))


def features(item: dict) -> tuple[float, ...]:
    rows = item["rows"]
    h, w = len(rows), len(rows[0])
    raster = []
    # Center-sampled silhouette occupancy at a common scale emphasizes outline
    # while preserving bent and concave differences independent of source size.
    for gy in range(10):
        y = min(h - 1, int((gy + 0.5) * h / 10))
        for gx in range(10):
            x = min(w - 1, int((gx + 0.5) * w / 10))
            raster.append(1.0 if rows[y][x] == "1" else 0.0)
    return tuple(raster + [w / h, item["area"] / (w * h)])


def distance(a: tuple[float, ...], b: tuple[float, ...]) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def choose_farthest(items: list[dict], count: int) -> list[dict]:
    if count <= 0 or not items:
        return []
    feats = {id(item): features(item) for item in items}
    compactness = lambda item: -item["area"] / (item["width"] * item["height"])
    # Start with a dense, compact mass; subsequent picks maximize shape distance.
    selected = [min(items, key=lambda x: (compactness(x), x["map"], x["y"], x["x"]))]
    while len(selected) < min(count, len(items)):
        remaining = [item for item in items if item not in selected]
        best = max(remaining, key=lambda item: (
            min(distance(feats[id(item)], feats[id(chosen)]) for chosen in selected),
            -abs(item["area"] - 110), item["map"], -item["y"], -item["x"]))
        selected.append(best)
    return selected


def candidates() -> list[dict]:
    roots = ROOT / "Run" / "Data" / "Amiga"
    source = []
    for path in sorted(roots.glob("mapm*.map"), key=lambda p: (int(p.stem[4:]), p.name)):
        source.extend(components(path))
    unique = {}
    for item in source:
        unique.setdefault(canonical(item["rows"]), item)
    return list(unique.values())


def select(items: list[dict]) -> list[dict]:
    ice = sorted((item for item in items if item["source"] == "ice"),
                 key=lambda x: (x["map"], x["y"], x["x"]))
    chosen_ice = choose_farthest(ice, ICE_TARGET)
    used = {canonical(x["rows"]) for x in chosen_ice}
    jungle = [item for item in items if item["source"] == "jungle" and canonical(item["rows"]) not in used]
    chosen = chosen_ice + choose_farthest(jungle, TARGET - len(chosen_ice))
    if len(chosen) < 16:
        used = {canonical(x["rows"]) for x in chosen}
        chosen.extend(choose_farthest([item for item in items if canonical(item["rows"]) not in used],
                                     min(TARGET - len(chosen), 24 - len(chosen))))
    return chosen


def emit_js(items: list[dict], path: Path) -> None:
    lines = ["// Generated from complete connected tree masks in shipped Amiga maps.",
             "// Shapes carry no tile IDs; biome terrain smoothers supply all art.",
             "var MapGen = MapGen || {};",
             "MapGen.ForestSilhouettes ="]
    records = []
    for item in items:
        records.append({key: item[key] for key in ("source", "map", "x", "y", "width", "height", "rows")})
    lines.append(json.dumps(records, separators=(",", ":"), ensure_ascii=True) + ";")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def emit_contact(items: list[dict], path: Path) -> None:
    cell_w, cell_h, label_h = 180, 164, 24
    columns = 4
    rows = math.ceil(len(items) / columns)
    image = Image.new("RGB", (columns * cell_w, rows * (cell_h + label_h)), "#f2f5f7")
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype("arial.ttf", 13)
    except OSError:
        font = ImageFont.load_default()
    for index, item in enumerate(items):
        ox, oy = (index % columns) * cell_w, (index // columns) * (cell_h + label_h)
        draw.text((ox + 5, oy + 4), f"{item['source']} {item['map']} ({item['width']}×{item['height']})",
                  fill="#18212a", font=font)
        scale = min(8, (cell_w - 24) // item["width"], (cell_h - 20) // item["height"])
        x0 = ox + (cell_w - item["width"] * scale) // 2
        y0 = oy + label_h + (cell_h - item["height"] * scale) // 2
        for y, line in enumerate(item["rows"]):
            for x, bit in enumerate(line):
                if bit == "1":
                    draw.rectangle((x0 + x * scale, y0 + y * scale,
                                    x0 + (x + 1) * scale - 1, y0 + (y + 1) * scale - 1),
                                   fill="#288b4c")
    image.save(path)


def main() -> None:
    all_items = candidates()
    chosen = select(all_items)
    if not 16 <= len(chosen) <= 24:
        raise SystemExit(f"expected 16–24 complete unique silhouettes, found {len(chosen)}")
    js_path = ROOT / "Run" / "Scripts" / "MapGen" / "ForestSilhouettes.js"
    contact_path = ROOT / "MapDumps" / "CompoundStudy" / "ForestSilhouettes.png"
    contact_path.parent.mkdir(parents=True, exist_ok=True)
    emit_js(chosen, js_path)
    emit_contact(chosen, contact_path)
    print(f"sourceMaps={sum(1 for p in (ROOT / 'Run' / 'Data' / 'Amiga').glob('mapm*.map'))}; "
          f"uniqueMasks={len(all_items)}; selected={len(chosen)}; "
          f"ice={sum(x['source']=='ice' for x in chosen)}; "
          f"jungle={sum(x['source']=='jungle' for x in chosen)}")
    print(js_path)
    print(contact_path)


if __name__ == "__main__":
    main()
