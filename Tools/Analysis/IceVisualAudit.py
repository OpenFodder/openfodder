"""Definite ice artwork defects in saved tiles, independent of generator state."""
from tile_semantics import ICE_GREEN_TREE_TILES, ICE_TREE_BODY_TILES


def audit_ice(world, catalog):
    if (world["prefix"], world.get("sub_variant")) != ("ice", "sub0"):
        return []
    tiles = [[t & 0x1FF for t in row] for row in world["tiles"]]
    width, height = world["width"], world["height"]
    findings = []

    # There is no snow/shallow or snow/deep transition in this atlas. A broad
    # contact between those materials means the intermediate ice apron is gone.
    for y in range(height):
        for x in range(width):
            a = catalog.get(tiles[y][x])
            if a is None:
                continue
            for dx, dy, side, opposite in ((1, 0, "E", "W"), (0, 1, "S", "N")):
                nx, ny = x + dx, y + dy
                if nx >= width or ny >= height:
                    continue
                b = catalog.get(tiles[ny][nx])
                if b is None:
                    continue
                contact = sum((ca == "S" and cb in "eW") or
                              (cb == "S" and ca in "eW")
                              for ca, cb in zip(a.edges[side], b.edges[opposite]))
                if contact >= 8:
                    findings.append(dict(rule="ice_missing_shore_apron", severity="error",
                        x=x, y=y, neighbour=[nx, ny], direction=side,
                        tiles=[tiles[y][x], tiles[ny][nx]], mismatchPixels=contact))

    # Canopy edge tiles need a canopy or trunk above/below. Ignore boundaries
    # and unknown neighbouring art: buildings/cliffs can legitimately obscure
    # the support. Group long horizontal strips into one actionable finding.
    def unsupported(x, y):
        if tiles[y][x] not in ICE_GREEN_TREE_TILES:
            return False
        for ny in (y - 1, y + 1):
            tid = tiles[ny][x]
            if tid in ICE_TREE_BODY_TILES or tid not in catalog:
                return False
            if not set("".join(catalog[tid].edges.values())) <= set("SIeW"):
                return False
        return True

    for y in range(1, height - 1):
        x = 1
        while x < width - 1:
            if not unsupported(x, y):
                x += 1
                continue
            start = x
            while x < width - 1 and unsupported(x, y):
                x += 1
            if x - start >= 3:
                findings.append(dict(rule="ice_unsupported_canopy_strip", severity="error",
                    x=start, y=y, cells=x-start, bounds=[start, y, x-1, y],
                    tiles=tiles[y][start:x]))
    return findings
