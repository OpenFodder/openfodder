#!/usr/bin/env python3
"""Check which sand-center beach tiles open to SE (sand on N+W, water on S+E).

Tile 279 edges: N: SSSSSSSSSSSSSSSS, E: S.....WWWWWWWWWW, S: S.WWWWWWWWWWWWWW, W: SSSSSSSSSSSSSSSS

That's 'sand on N and W, water dominating S and E' — i.e. the corner faces SE water.
"""
sand_center = {
    "256": {"N":"SSSSSSSSSSSSSSSS","E":"SSSSSSSSSSSSSSSS","S":"SSSSSSSSSSSSSSSS","W":"SSSSSSSSSSSSSSSS"},
    "257": {"N":"SSSSSSSSSSSSSSSS","E":"SSSSSSSSSSSSSSSS","S":"SSSSSSSSSSSSSSSS","W":"SSSSSSSSSSSSSSSS"},
    "258": {"N":"SSSSSSSSSSSSSSSS","E":"SSSSSSSSSWWWWWWW","S":"S...WWWWWWWWWWWW","W":"SSSSSSSSSSSSSSSS"},
    "259": {"N":"SSSSSSSSSSSSSSSS","E":"SSSSSSSSS.WWWWWW","S":"WWWWWWWWWWWWWWWW","W":"SSSSSSSS.WWWWWWW"},
    "277": {"N":"GGGGGGGGGGGGGGGG","E":"SSSSSSSSSSSSSSSS","S":"SSSSSSSSSSSSSSSS","W":"GGGGGGGGSSSSSSSS"},
    "279": {"N":"SSSSSSSSSSSSSSSS","E":"S.....WWWWWWWWWW","S":"S.WWWWWWWWWWWWWW","W":"SSSSSSSSSSSSSSSS"},
    "292": {"N":"GGGGGGGGGSSSSSSS","E":"SSSSSSSSSSSSSSSS","S":"SSSSSSSSSSSSSSSS","W":"GGGGGGGGGGGGGGGG"},
    "293": {"N":"SSSSSSSSSSSSSSSS","E":"SS.WWWWWWWWWWWWW","S":"SSSSSSSSSSWWWWWW","W":"SSSSSSSSSSSSSSSS"},
    "294": {"N":"SSSSSSSSSSWWWWWW","E":"WWWWWWWWWWWWWWWW","S":"SSSSSSSSSSWWWWWW","W":"SSSSSSSSSSSSSSSS"},
    "295": {"N":"SSSSSSSSSSWWWWWW","E":"WWWWWWWWWWWWWWWW","S":"SWWWWWWWWWWWWWWW","W":"SSSSSSSSSSSSSSSS"},
    "336": {"N":"SSSSSSSSSSSSSSSS","E":"SSSSSSSSSSSSSSSS","S":"GGGGGGGGGSSSSSSS","W":"SGGGGGGGGGGGGGGG"},
    "339": {"N":"S.WWWWWWWWWWWWWW","E":"WWWWWWWWWWWWWWWW","S":"SSSSSSSSSSSSSSSS","W":"SSSSSSSSSSSSSSSS"},
    "357": {"N":"SSSSSSSSS.WWWWWW","E":"WWWWWWWWWWWWWWWW","S":"SSSSSSSSSSSSSSSS","W":"SSSSSSSSSSSSSSSS"},
}

def class_of(edge):
    """N-W-edge or sand/water/grass dominant."""
    chars = [c for c in edge if c in "SWG"]
    if not chars:
        return "?"
    s = chars.count("S")
    w = chars.count("W")
    g = chars.count("G")
    total = s+w+g
    if g > 0.5*total: return "G"
    if w > 0.5*total: return "W"
    if s > 0.5*total: return "S"
    return "MIX"

print("Tile  N    E    S    W    Pattern")
print("---- --- --- --- ---  ---------------")
for tid, e in sand_center.items():
    n, ee, s, w = class_of(e["N"]), class_of(e["E"]), class_of(e["S"]), class_of(e["W"])
    pat = f"N={n} E={ee} S={s} W={w}"
    is_se_corner = (n == "S" and w == "S" and ee == "W" and s == "W")
    print(f" {tid}  {n:3} {ee:3} {s:3} {w:3}  {pat}  {'<-- SE corner' if is_se_corner else ''}")

# Also enumerate ALL sand-center corners by direction
print("\nDirection summary:")
print("Tile  Corner-shape (NW=sand-only quadrant)")
for tid, e in sand_center.items():
    n_dom = class_of(e["N"])
    e_dom = class_of(e["E"])
    s_dom = class_of(e["S"])
    w_dom = class_of(e["W"])
    # Identify which quadrant is the sand-only "interior"
    sand_dirs = [d for d, c in zip("NESW", (n_dom, e_dom, s_dom, w_dom)) if c == "S"]
    water_dirs = [d for d, c in zip("NESW", (n_dom, e_dom, s_dom, w_dom)) if c == "W"]
    print(f" {tid}  sand_sides={sand_dirs}  water_sides={water_dirs}")
