#!/usr/bin/env python3
"""
Offline diagnostic for the ice Wang-tile edge matcher.

Loads the persisted post-FixCharMap char map and the final placed tile-id
layer for a seed, then for each cell in a target list:
  1. enumerates byCenter[cls] candidates per the C++ buildCandidates rules
  2. scores every candidate via the relax-pass scoreCandidateFinal (4-neighbour)
  3. dumps the top-N candidates with edge breakdowns

This lets us see WHY the matcher picks a particular tile, what the runner-up
score gap is, and whether any clearly-better tile is being filtered out.

Pure read-only — does not modify source, does not require a rebuild.

Usage:
    py Tools/Probes/_audit_edge_scorer.py --seed 832202380 \
        --cells "39,24 40,23 41,22 42,21 68,52 69,51"

If --cells is omitted, the probe enumerates every cell whose placed tile is
in the artifact list (default: 151) and dumps each.
"""

import argparse, json, os, re, sys
from typing import Dict, List, Optional, Tuple

# ---------- atlas loader (parses Run/Scripts/MapGen/Terrain/Smoothing/Data/IceTileEdges.js) ----------

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ATLAS_PATH = os.path.join(ROOT, "Run", "Scripts", "MapGen", "Terrain", "Smoothing", "Data", "IceTileEdges.js")

CLASS_GLYPH = {"snow": "S", "ice": "I", "shallow": "e", "deep": "W"}
GLYPH_BIT   = {"S": 1, "I": 2, "e": 4, "W": 8}

def load_atlas() -> dict:
    with open(ATLAS_PATH, "r", encoding="utf-8") as f:
        text = f.read()
    # Extract MapGen.Terrain.Smoothing.IceTileEdges = { ... }
    m = re.search(r"MapGen\.Terrain\.Smoothing\.IceTileEdges\s*=\s*(\{.*\});", text, re.DOTALL)
    if not m:
        raise SystemExit("Atlas object not found in " + ATLAS_PATH)
    body = m.group(1)
    # The atlas file is a JS-object literal; convert to JSON. Keys may be
    # bare identifiers — quote them. Strings already double-quoted.
    body = re.sub(r'(\{|,)\s*([A-Za-z_][A-Za-z0-9_]*)\s*:', r'\1 "\2":', body)
    obj = json.loads(body)
    # Convert per-tile records: glyph edges, contentsMask, center glyph
    tiles = {}
    for tid_s, rec in obj["tiles"].items():
        tid = int(tid_s)
        center = rec.get("center", "")
        center_g = CLASS_GLYPH.get(center, "")
        contents = rec.get("contents", [])
        contents_mask = 0
        for c in contents:
            g = CLASS_GLYPH.get(c, "")
            if g in GLYPH_BIT:
                contents_mask |= GLYPH_BIT[g]
        edges = rec["edges"]
        terrain = rec.get("terrainEdges", edges)
        tiles[tid] = {
            "center":   center_g,
            "contents": contents_mask,
            # match C++ ordering: 0=N, 1=E, 2=S, 3=W
            "edges":    [edges["N"], edges["E"], edges["S"], edges["W"]],
            "terrain":  [terrain["N"], terrain["E"], terrain["S"], terrain["W"]],
        }
    by_center = {}
    for cls, ids in obj["byCenter"].items():
        g = CLASS_GLYPH.get(cls, "")
        if g:
            by_center[g] = list(ids)
    return {"tiles": tiles, "byCenter": by_center}

# ---------- char-to-class map (mirrors IceCharProducer.charToClass) ----------

# Note: ice-render specific — ground=#, water=., bank=~, wet=W, tree=T, path=+
# Shore semantics: shallow=e (used internally as bank '~' renders shallow center;
# deep=W (water '.' is deep). Snow=S (ground '#' is snow). Ice=I (wet 'W' is ice).
# Tree/path map to S as well (same surface class).
CHAR_TO_CLASS = {
    "#": "S",   # ground -> snow
    "+": "S",   # path   -> snow
    "T": "S",   # tree   -> snow
    "M": "S",
    "L": "S",
    "R": "S",
    "W": "I",   # wet    -> ice
    "~": "e",   # bank   -> shallow
    ".": "W",   # water  -> deep
}
DEFAULT_CLASS = "S"

# ---------- file loaders ----------

def load_charmap(path: str) -> Tuple[List[str], int, int]:
    rows = []
    W, H = 0, 0
    with open(path, "r") as f:
        for line in f:
            line = line.rstrip("\n")
            # Header lines are exactly "# " followed by metadata. Char-map data
            # lines may begin with the snow glyph "#" — match the header marker
            # explicitly with a trailing space so we don't strip data rows.
            if line.startswith("# Size:"):
                m = re.match(r"# Size:\s*(\d+)x(\d+)", line)
                if m:
                    W, H = int(m.group(1)), int(m.group(2))
                continue
            if line.startswith("# ") or not line.strip():
                continue
            rows.append(line)
    if not rows:
        raise SystemExit(f"Empty char map: {path}")
    if W == 0:
        W = len(rows[0])
        H = len(rows)
    return rows, W, H

def load_tilemap(path: str) -> List[List[int]]:
    rows = []
    in_g = False
    with open(path, "r") as f:
        for line in f:
            line = line.rstrip()
            if line.startswith("begin"):
                in_g = True
                continue
            if line.startswith("end"):
                in_g = False
                continue
            if in_g and line.strip():
                rows.append([int(x) for x in line.split(",")])
    return rows

# ---------- scorer (verbatim port of IceEdgeMatcher.cpp) ----------

def edge_glyphs_disjoint(a: str, b: str) -> bool:
    if a == "." or b == ".": return False
    if a == "S": return b == "W" or b == "e"
    if b == "S": return a == "W" or a == "e"
    if a == "I": return b == "W"
    if b == "I": return a == "W"
    return False

def score_edge_hint(candidate_edge: str, hint: str) -> Tuple[float, dict]:
    if not hint:
        return 0.0, {"n": 0, "bad": 0, "soft": 0}
    disjoint = ""
    if hint == "S":   disjoint = "We"
    elif hint == "I": disjoint = "W"
    elif hint == "e": disjoint = "S"
    elif hint == "W": disjoint = "SI"
    soft = ""
    if hint == "e": soft = "IW"
    n = bad = soft_count = 0
    for c in candidate_edge:
        if c == hint: n += 1
        elif c in disjoint and c: bad += 1
        elif c in soft and c: soft_count += 1
    return float(n*4 - bad*8 - soft_count*10), {"n": n, "bad": bad, "soft": soft_count}

def count_edge_glyphs(edge: str, glyphs: str) -> int:
    return sum(1 for c in edge if c in glyphs)

def score_edge_context(edge: str, hint: str) -> float:
    if not hint:
        return 0.0
    if hint == "e":
        deep = count_edge_glyphs(edge, "W")
        ice  = count_edge_glyphs(edge, "I")
        s = -80.0*(deep-3) if deep > 3 else 0.0
        s += -80.0*(ice-4) if ice > 4 else 0.0
        return s
    if hint == "I":
        water = count_edge_glyphs(edge, "W")
        return -90.0*(water-1) if water > 1 else 0.0
    if hint == "S":
        water = count_edge_glyphs(edge, "We")
        return -90.0*(water-1) if water > 1 else 0.0
    if hint == "W":
        land = count_edge_glyphs(edge, "SI")
        return -80.0*(land-3) if land > 3 else 0.0
    return 0.0

def score_edge_match(candidate_edge: str, neighbour_edge: Optional[str],
                     candidate_terrain: str, neighbour_terrain: Optional[str],
                     hint: str) -> Tuple[float, dict]:
    visual_bias = 0.0
    if hint and candidate_terrain and candidate_terrain != candidate_edge:
        vc = score_edge_context(candidate_edge, hint)
        if vc < 0.0:
            visual_bias = vc * 0.25

    breakdown = {"hint": hint, "visual_bias": visual_bias}

    if neighbour_edge is not None:
        if candidate_edge == neighbour_edge:
            edge_score = 100.0
            breakdown["match"] = "exact"
        else:
            cand_class = candidate_terrain if candidate_terrain else candidate_edge
            ne_class = neighbour_terrain if neighbour_terrain else neighbour_edge
            same = bad = 0
            for i in range(16):
                cg = cand_class[i]
                ng = ne_class[i]
                if cg == ng: same += 1
                elif edge_glyphs_disjoint(cg, ng): bad += 1
            edge_score = -50.0 + (same * 150.0)/16.0 - (bad * 4.0)
            breakdown["match"] = f"same={same} bad={bad}"
        breakdown["edge_score"] = edge_score

        hint_edge = candidate_terrain if candidate_terrain else candidate_edge
        h_score, h_detail = score_edge_hint(hint_edge, hint)
        c_score = score_edge_context(hint_edge, hint)
        breakdown["hint_score"] = h_score
        breakdown["hint_detail"] = h_detail
        breakdown["context_score"] = c_score
        return edge_score + h_score + c_score + visual_bias, breakdown

    hint_edge = candidate_terrain if candidate_terrain else candidate_edge
    h_score, h_detail = score_edge_hint(hint_edge, hint)
    c_score = score_edge_context(hint_edge, hint)
    breakdown["edge_score"] = 0.0
    breakdown["hint_score"] = h_score
    breakdown["hint_detail"] = h_detail
    breakdown["context_score"] = c_score
    breakdown["match"] = "no neighbour"
    return h_score + c_score + visual_bias, breakdown

def score_structural_bias(rec: dict) -> float:
    cg = rec["center"]
    if not cg:
        return 0.0
    structural = 0
    for e in range(4):
        edge = rec["terrain"][e] if rec["terrain"][e] else rec["edges"][e]
        for c in edge:
            if c == cg:
                structural += 1
    return -150.0 if structural < 4 else 0.0

# ---------- candidate filtering ----------

def class_at(chars: List[str], W: int, H: int, x: int, y: int) -> str:
    if x < 0 or y < 0 or x >= W or y >= H:
        return DEFAULT_CLASS
    c = chars[y][x] if x < len(chars[y]) else DEFAULT_CLASS
    return CHAR_TO_CLASS.get(c, DEFAULT_CLASS)

def class_content_bit(g: str) -> int:
    return GLYPH_BIT.get(g, 0)

def is_aquatic(g: str) -> bool:
    return g == "e" or g == "W"

def is_aquatic_shore(chars, W, H, x, y, cls) -> bool:
    if cls != "I":
        return False
    return (is_aquatic(class_at(chars, W, H, x, y-1)) or
            is_aquatic(class_at(chars, W, H, x+1, y)) or
            is_aquatic(class_at(chars, W, H, x, y+1)) or
            is_aquatic(class_at(chars, W, H, x-1, y)))

def aquatic_ice_orientation_allowed(rec, chars, W, H, x, y, cls) -> bool:
    if not is_aquatic(cls) or not (rec["contents"] & 2):
        return True
    dxs = [0, 1, 0, -1]
    dys = [-1, 0, 1, 0]
    has_match = False
    for d in range(4):
        edge = rec["terrain"][d] if rec["terrain"][d] else rec["edges"][d]
        ice_pix = count_edge_glyphs(edge, "I")
        nb_cls = class_at(chars, W, H, x+dxs[d], y+dys[d])
        if nb_cls == "I":
            if ice_pix >= 4:
                has_match = True
        else:
            if ice_pix > 2:
                return False
    return has_match

def shoreline_transition_contents(chars, W, H, x, y, cls):
    """Mirrors IceRenderPipeline.js:shorelineTransitionContents.

    Includes the 2026-06-12 diagonal-step relaxation: at a shallow-center
    cell whose cardinal pattern is two adjacent ice neighbours + two
    adjacent aquatic (shallow/deep) neighbours, the contents requirement
    is dropped so the matcher picks from the full byCenter['shallow'] pool.
    """
    if cls not in ("I", "e", "W"):
        return None
    has_ice = (cls == "I"); has_shallow = (cls == "e"); has_deep = (cls == "W")
    has_snow = False
    cls_by_dir = ['', '', '', '']  # N, E, S, W
    dirs = [(0,-1),(1,0),(0,1),(-1,0)]
    for i, (dx, dy) in enumerate(dirs):
        nx, ny = x+dx, y+dy
        if nx<0 or ny<0 or nx>=W or ny>=H: continue
        c = class_at(chars, W, H, nx, ny)
        cls_by_dir[i] = c
        if c == "I": has_ice = True
        elif c == "e": has_shallow = True
        elif c == "W": has_deep = True
        elif c == "S": has_snow = True
    if has_snow: return None
    # Diagonal-step relaxation
    if cls == "e" and has_ice and has_shallow and has_deep:
        cN, cE, cS, cW = cls_by_dir
        def is_aq(c): return c == "e" or c == "W"
        nw = cN == "I" and cW == "I" and is_aq(cE) and is_aq(cS)
        ne = cN == "I" and cE == "I" and is_aq(cW) and is_aq(cS)
        sw = cS == "I" and cW == "I" and is_aq(cN) and is_aq(cE)
        se = cS == "I" and cE == "I" and is_aq(cN) and is_aq(cW)
        if nw or ne or sw or se:
            return None
    if has_ice and has_shallow and has_deep:
        return 2|4|8
    if has_ice and has_shallow:
        return 2|4
    if has_shallow and has_deep:
        return 4|8
    return None

def build_candidates(atlas, chars, W, H, x, y, cls, req_contents_mask=None, req_center=None):
    """Mirrors C++ buildCandidates exactly."""
    by_center = atlas["byCenter"]
    base = list(by_center.get(cls, []))
    if not base:
        return []
    seen = set(base)
    cands = list(base)
    if cls == "S":
        west  = class_at(chars, W, H, x-1, y) == "e"
        east  = class_at(chars, W, H, x+1, y) == "e"
        north = class_at(chars, W, H, x, y-1) == "e"
        south = class_at(chars, W, H, x, y+1) == "e"
        if (west or east) and (north or south):
            for tid in by_center.get("I", []):
                if tid not in seen:
                    seen.add(tid)
                    cands.append(tid)
    # In real path, hints can also widen with cls-mismatched hint glyphs.
    # We don't have a separate hints buffer here — hints derive from class_at.
    for hg in [class_at(chars, W, H, x, y-1),
               class_at(chars, W, H, x-1, y),
               class_at(chars, W, H, x, y+1),
               class_at(chars, W, H, x+1, y)]:
        if hg and hg != cls and hg in by_center:
            for tid in by_center[hg]:
                if tid not in seen:
                    seen.add(tid)
                    cands.append(tid)

    if req_center:
        f = [t for t in cands if atlas["tiles"].get(t, {}).get("center") == req_center]
        if f:
            cands = f

    if req_contents_mask is not None:
        f = [t for t in cands if atlas["tiles"].get(t, {}).get("contents") == req_contents_mask]
        if f:
            cands = f

    # cls bit filter
    cls_bit = class_content_bit(cls)
    if cls_bit:
        f = [t for t in cands if (atlas["tiles"].get(t, {}).get("contents", 0) & cls_bit)]
        if f:
            cands = f

    if is_aquatic(cls):
        f = [t for t in cands if aquatic_ice_orientation_allowed(atlas["tiles"][t], chars, W, H, x, y, cls)]
        if f:
            cands = f

    if is_aquatic_shore(chars, W, H, x, y, cls):
        f = [t for t in cands if (atlas["tiles"][t]["contents"] & (4|8)) and not (atlas["tiles"][t]["contents"] & 1)]
        if f:
            cands = f

    return cands

def score_candidate_final(atlas, chars, W, H, tile_layer, x, y, tid):
    cls = class_at(chars, W, H, x, y)
    rec = atlas["tiles"].get(tid)
    if not rec:
        return -1e9, {}

    def neighbour(nx, ny):
        if nx < 0 or ny < 0 or nx >= W or ny >= H: return None
        n_tid = tile_layer[ny][nx]
        return atlas["tiles"].get(n_tid)

    nN = neighbour(x, y-1); nE = neighbour(x+1, y); nS = neighbour(x, y+1); nW = neighbour(x-1, y)

    hN = class_at(chars, W, H, x, y-1)
    hW = class_at(chars, W, H, x-1, y)
    hS = class_at(chars, W, H, x, y+1)
    hE = class_at(chars, W, H, x+1, y)

    def edge_match(dir_idx, nb, hint):
        nb_visual  = nb["edges"]   [(dir_idx+2) % 4] if nb else None
        nb_terrain = nb["terrain"][(dir_idx+2) % 4] if nb else None
        return score_edge_match(rec["edges"][dir_idx], nb_visual,
                                rec["terrain"][dir_idx], nb_terrain, hint)

    sN, bN = edge_match(0, nN, hN)
    sE, bE = edge_match(1, nE, hE)
    sS, bS = edge_match(2, nS, hS)
    sW, bW = edge_match(3, nW, hW)

    bias = score_structural_bias(rec)
    total = sN + sE + sS + sW + bias

    return total, {
        "tid": tid,
        "center": rec["center"],
        "contents": rec["contents"],
        "edges_N": rec["edges"][0],
        "edges_E": rec["edges"][1],
        "edges_S": rec["edges"][2],
        "edges_W": rec["edges"][3],
        "scoreN": sN, "scoreE": sE, "scoreS": sS, "scoreW": sW,
        "bias": bias, "total": total,
        "breakN": bN, "breakE": bE, "breakS": bS, "breakW": bW,
        "hN": hN, "hW": hW, "hS": hS, "hE": hE,
    }

# ---------- main probe ----------

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, required=True)
    ap.add_argument("--cells", type=str, default="",
                    help="Space-separated 'x,y' pairs. If empty, auto-find every 151 cell.")
    ap.add_argument("--target-tile", type=int, default=151,
                    help="Used for auto-discovery when --cells is empty.")
    ap.add_argument("--top", type=int, default=12)
    ap.add_argument("--charmap", type=str, default="")
    ap.add_argument("--tilemap", type=str, default="")
    args = ap.parse_args()

    seed = args.seed
    charmap_path = args.charmap or os.path.join(ROOT, "Run", f"icecharmap_{seed}.txt")
    tilemap_path = args.tilemap or os.path.join(ROOT, "Run", f"icetiles_after_repeating_shore_{seed}.txt")

    chars, W, H = load_charmap(charmap_path)
    tile_layer = load_tilemap(tilemap_path)
    atlas = load_atlas()

    # cell list
    cells = []
    if args.cells.strip():
        for tok in args.cells.split():
            x, y = tok.split(",")
            cells.append((int(x), int(y)))
    else:
        for y in range(len(tile_layer)):
            for x in range(len(tile_layer[y])):
                if tile_layer[y][x] == args.target_tile:
                    cells.append((x, y))

    if not cells:
        print("No cells to probe.")
        return

    print(f"# Edge-scorer audit. seed={seed} W={W} H={H}")
    print(f"# atlas tiles={len(atlas['tiles'])} byCenter classes={list(atlas['byCenter'].keys())}")
    print(f"# Probing {len(cells)} cell(s).")
    print()

    for (x, y) in cells:
        cls = class_at(chars, W, H, x, y)
        placed = tile_layer[y][x] if y < len(tile_layer) and x < len(tile_layer[y]) else None
        cN = class_at(chars,W,H,x,y-1); cE=class_at(chars,W,H,x+1,y); cS=class_at(chars,W,H,x,y+1); cW=class_at(chars,W,H,x-1,y)
        nN = tile_layer[y-1][x] if y>0 else None
        nE = tile_layer[y][x+1] if x+1<len(tile_layer[y]) else None
        nS = tile_layer[y+1][x] if y+1<len(tile_layer) else None
        nW = tile_layer[y][x-1] if x>0 else None
        chN = chars[y-1][x] if y>0 else "?"
        chS = chars[y+1][x] if y+1<H else "?"
        chWc = chars[y][x-1] if x>0 else "?"
        chE = chars[y][x+1] if x+1<W else "?"
        char_self = chars[y][x] if x<len(chars[y]) else "?"

        print("=" * 90)
        print(f"## ({x},{y})  char='{char_self}' cls={cls}  placed_tile={placed}")
        print(f"   chars  N='{chN}' S='{chS}' W='{chWc}' E='{chE}'")
        print(f"   class  N={cN}  E={cE}  S={cS}  W={cW}")
        print(f"   placed N={nN} E={nE} S={nS} W={nW}")

        req_mask = shoreline_transition_contents(chars, W, H, x, y, cls)
        cands = build_candidates(atlas, chars, W, H, x, y, cls, req_contents_mask=req_mask)
        print(f"   requiredContents mask: {req_mask}  (S={1 if (req_mask or 0)&1 else 0} I={1 if (req_mask or 0)&2 else 0} e={1 if (req_mask or 0)&4 else 0} W={1 if (req_mask or 0)&8 else 0})")
        scored = []
        for tid in cands:
            total, detail = score_candidate_final(atlas, chars, W, H, tile_layer, x, y, tid)
            scored.append((total, tid, detail))
        scored.sort(key=lambda r: -r[0])

        # mark which are in byCenter[cls] vs widened
        base_set = set(atlas["byCenter"].get(cls, []))

        print(f"   Candidates: {len(cands)}    top {args.top}:")
        for i, (total, tid, d) in enumerate(scored[:args.top]):
            star = " " if tid in base_set else "*"
            placed_marker = "<--" if tid == placed else ""
            print(f"   #{i+1:>2} tile {tid:>3}{star}  total={total:>+8.2f}  "
                  f"N={d['scoreN']:>+7.2f} E={d['scoreE']:>+7.2f} "
                  f"S={d['scoreS']:>+7.2f} W={d['scoreW']:>+7.2f}  "
                  f"bias={d['bias']:>+7.1f}  center={d['center']!r} {placed_marker}")
            print(f"        edges N='{d['edges_N']}' S='{d['edges_S']}' W='{d['edges_W']}' E='{d['edges_E']}'")
        if not scored:
            print("   (no candidates)")
        else:
            # show why placed lost (or won)
            placed_idx = next((i for i,(_,tid,_) in enumerate(scored) if tid == placed), -1)
            if placed_idx >= 0:
                placed_score = scored[placed_idx][0]
                top_score = scored[0][0]
                gap = top_score - placed_score
                print(f"   placed_rank={placed_idx+1}/{len(scored)}  gap_to_top={gap:+.2f}")
            else:
                print(f"   placed tile {placed} was NOT in candidate list.")
        print()

if __name__ == "__main__":
    main()
