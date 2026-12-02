"""Extract turret-base placement conventions from ALL shipped ICE maps.

Answers:
 (1) Is every type-84/85 turret sprite on a 381->382 horizontal base pair? baseless?
 (2) Distribution of min-Chebyshev distance from each 381/382 base cell to nearest
     water-feature tile (engine center feature 5=ShallowWater, 6=DeepWater).
 (3) Do any base cells have an orthogonal (N/S/E/W) water neighbour? how common?
 (4) Where do turrets sit relative to player start (sprite type 0 clusters) and objectives?
"""
import struct, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "Lib"))
import cf1_loader, tile_semantics as ts

sem = ts.build_semantics("ice", "sub0")
WATER = {5, 6}
amiga = cf1_loader.repo_root() / "Run" / "Data" / "Amiga"

def center_feat(tid):
    h = sem.hit(tid & 0x1FF)
    return h.center_feature if h else None

def load_sprites(path):
    """spt: 10 bytes/sprite = 5 big-endian words. type=word[4], X=word[2], Y=word[3]."""
    data = path.read_bytes()
    n = len(data) // 10
    out = []
    for i in range(n):
        rec = data[i*10:i*10+10]
        if len(rec) < 10:
            break
        words = struct.unpack(">5H", rec)
        out.append({"type": words[4], "x": words[2], "y": words[3],
                    "w0": words[0], "w1": words[1]})
    return out

# Gather all ice maps
ice_stems = []
for i in range(1, 73):
    p = amiga / f"mapm{i}.map"
    m = cf1_loader.load_map(p)
    if m and m["biome"] == "Ice":
        ice_stems.append((f"mapm{i}", m))

print(f"=== {len(ice_stems)} ICE-biome maps found ===\n")

# ---- per-map analysis ----
all_margins = []          # margins of base cells to water
all_ortho = []            # per base cell: has orthogonal water neighbour (bool)
total_turrets = 0
turrets_with_base = 0
turrets_baseless = 0
total_base_pairs = 0
total_base_cells = 0
maps_with_turrets = 0
maps_without_water = []

# turret-vs-start summary
rel_summary = []

for stem, m in ice_stems:
    tiles = m["tiles"]; H = len(tiles); W = len(tiles[0])
    def tid(x, y):
        return tiles[y][x] & 0x1FF if 0 <= x < W and 0 <= y < H else -1

    # base cells (tile-space)
    bases = [(x, y) for y in range(H) for x in range(W) if tid(x, y) in (381, 382)]
    cell381 = [(x, y) for (x, y) in bases if tid(x, y) == 381]
    cell382 = [(x, y) for (x, y) in bases if tid(x, y) == 382]
    # detect 381->382 horizontal pairs
    pairs = [(x, y) for (x, y) in cell381 if tid(x+1, y) == 382]

    water = [(x, y) for y in range(H) for x in range(W) if center_feat(tid(x, y)) in WATER]
    wset = set(water)

    # sprites
    sp = load_sprites(amiga / f"{stem}.spt")
    # sprite X,Y given as word[2],word[3]; task says add 0x10 to X. Convert pixel->tile (/16).
    turrets = [s for s in sp if s["type"] in (84, 85)]
    starts = [s for s in sp if s["type"] == 0]

    # For each turret, find nearest 381/382 base cell. Turret sprite coords:
    # X = word[2] + 0x10 (pixels), Y = word[3] (pixels). tile = pixel // 16.
    def sprite_tile(s):
        tx = (s["x"] + 0x10) // 16
        ty = s["y"] // 16
        return tx, ty

    bset = set(bases)
    t_with = 0
    for t in turrets:
        tx, ty = sprite_tile(t)
        # turret should sit ON the 381 cell (base under it). check within radius 1
        hit = any(abs(tx-bx) <= 1 and abs(ty-by) <= 1 for (bx, by) in bases)
        if hit:
            t_with += 1
    turrets_with_base += t_with
    turrets_baseless += (len(turrets) - t_with)
    total_turrets += len(turrets)
    if turrets:
        maps_with_turrets += 1

    total_base_pairs += len(pairs)
    total_base_cells += len(bases)

    # margins + ortho for each base cell
    map_margins = []
    map_ortho = 0
    for (bx, by) in bases:
        if water:
            d = min(max(abs(bx-wx), abs(by-wy)) for (wx, wy) in water)
        else:
            d = None
        if d is not None:
            map_margins.append(d); all_margins.append(d)
        # orthogonal water neighbour
        ortho = any(center_feat(tid(bx+dx, by+dy)) in WATER
                    for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)))
        all_ortho.append(ortho)
        if ortho:
            map_ortho += 1

    if not water and bases:
        maps_without_water.append(stem)

    # turret vs start relative position
    rel = ""
    if turrets and starts:
        # start cluster centroid
        sx = sum((s["x"]+0x10)//16 for s in starts)/len(starts)
        sy = sum(s["y"]//16 for s in starts)/len(starts)
        tcx = sum(sprite_tile(t)[0] for t in turrets)/len(turrets)
        tcy = sum(sprite_tile(t)[1] for t in turrets)/len(turrets)
        rel = f"start~({sx:.0f},{sy:.0f}) turretCentroid~({tcx:.0f},{tcy:.0f}) dY={tcy-sy:+.0f}"

    if bases or turrets:
        print(f"{stem}: turrets={len(turrets)} (onBase={t_with}, baseless={len(turrets)-t_with}) "
              f"baseCells={len(bases)} 381={len(cell381)} 382={len(cell382)} pairs(381->382)={len(pairs)} "
              f"water={len(water)} margins={sorted(map_margins)[:8]} orthoWater={map_ortho}/{len(bases)} "
              f"starts={len(starts)} {rel}")

# ---- aggregate ----
from collections import Counter
print("\n=== AGGREGATE ===")
print(f"Total turrets(84/85): {total_turrets} across {maps_with_turrets} maps")
print(f"  on a base (within r=1): {turrets_with_base}  baseless: {turrets_baseless}")
print(f"Total base cells (381/382): {total_base_cells}; 381->382 horizontal pairs: {total_base_pairs}")
print(f"  => 2*pairs={2*total_base_pairs} cells in pairs vs {total_base_cells} total cells")

print("\n(2) Margin (Chebyshev to nearest water) distribution over base cells:")
mc = Counter(all_margins)
for d in sorted(mc):
    print(f"   margin={d}: {mc[d]} cells")
if all_margins:
    sm = sorted(all_margins)
    print(f"   min={sm[0]} max={sm[-1]} median={sm[len(sm)//2]} "
          f"mean={sum(sm)/len(sm):.2f} n={len(sm)}")
if maps_without_water:
    print(f"   maps with base cells but NO water at all: {maps_without_water}")

print("\n(3) Orthogonal (N/S/E/W) water neighbour on base cells:")
ortho_true = sum(1 for o in all_ortho if o)
print(f"   {ortho_true}/{len(all_ortho)} base cells have an orthogonal water neighbour "
      f"({100*ortho_true/max(1,len(all_ortho)):.1f}%)")
