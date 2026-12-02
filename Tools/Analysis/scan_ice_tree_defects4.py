"""Stricter pattern B: an isolated thin spike — a 1-wide column of N>=3 cells
where REMOVING that column from the comp leaves the rest connected and
SUBSTANTIALLY larger (the mass), AND the column attaches to the mass at only
ONE end (a true appendage, not a natural tapered edge of a curved blob)."""
from __future__ import annotations
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map

TREE_TILES = {152, 153, 154, 155,
              170, 171, 172, 173, 174, 175,
              190, 191, 192, 193, 194, 195, 196, 197, 198, 199,
              210, 211, 212, 213, 214, 215, 216, 217, 218, 219,
              230, 231, 232, 233, 234, 235, 236, 237, 238, 239,
              251, 360, 380}


def find_comps(tiles, w, h):
    visited = [[False]*w for _ in range(h)]
    comps = []
    for sy in range(h):
        for sx in range(w):
            if visited[sy][sx]:
                continue
            t = tiles[sy][sx] & 0x1FF
            if t not in TREE_TILES:
                visited[sy][sx] = True
                continue
            cells = set()
            stack = [(sx, sy)]
            visited[sy][sx] = True
            while stack:
                x, y = stack.pop()
                cells.add((x, y))
                for dx, dy in ((1,0),(-1,0),(0,1),(0,-1)):
                    nx, ny = x+dx, y+dy
                    if 0 <= nx < w and 0 <= ny < h and not visited[ny][nx]:
                        if (tiles[ny][nx] & 0x1FF) in TREE_TILES:
                            visited[ny][nx] = True
                            stack.append((nx, ny))
            comps.append(cells)
    return comps


def find_thin_spikes(comp):
    """Return list of (x, y_start, y_end) for genuine thin spike appendages.

    A spike at column x is a vertical run of cells where:
      - run length >= 3
      - cells (x-1, y) and (x+1, y) are both NOT in comp for the MIDDLE cells
        of the run (true 1-wide isolated column)
      - the spike attaches to the mass at most at one end (top OR bottom),
        not both
    """
    if len(comp) < 8:
        return []
    spikes = []
    by_x = {}
    for (x, y) in comp:
        by_x.setdefault(x, []).append(y)
    for x, ys in by_x.items():
        ys_sorted = sorted(ys)
        # Find runs
        runs = []
        cur = [ys_sorted[0]]
        for y in ys_sorted[1:]:
            if y == cur[-1] + 1:
                cur.append(y)
            else:
                runs.append(cur)
                cur = [y]
        runs.append(cur)
        for run in runs:
            if len(run) < 3:
                continue
            # Middle cells of the run must be 1-wide
            mid = run[1:-1]
            mid_one_wide = all((x-1, y) not in comp and (x+1, y) not in comp for y in mid)
            if not mid_one_wide:
                continue
            # End cells: at most one end can attach to mass (have neighbors)
            top_y, bot_y = run[0], run[-1]
            top_attached = (x-1, top_y) in comp or (x+1, top_y) in comp or (x, top_y-1) in comp
            bot_attached = (x-1, bot_y) in comp or (x+1, bot_y) in comp or (x, bot_y+1) in comp
            # An appendage attaches at exactly one end — the other end is a tip
            # (and a true spike has at least one attachment, otherwise it'd be a
            # disconnected component)
            if top_attached and bot_attached:
                # Bridge between two masses, not an appendage
                continue
            if not top_attached and not bot_attached:
                # Disconnected — shouldn't happen since comp is connected
                continue
            # The mass (rest of comp) must be much larger than the spike
            spike_len = len(run)
            mass_size = len(comp) - spike_len
            if mass_size < spike_len * 3:
                continue
            spikes.append((x, run[0], run[-1]))
    return spikes


def find_thin_spikes_h(comp):
    """Same as find_thin_spikes but for horizontal spikes (1-tall row)."""
    if len(comp) < 8:
        return []
    spikes = []
    by_y = {}
    for (x, y) in comp:
        by_y.setdefault(y, []).append(x)
    for y, xs in by_y.items():
        xs_sorted = sorted(xs)
        runs = []
        cur = [xs_sorted[0]]
        for x in xs_sorted[1:]:
            if x == cur[-1] + 1:
                cur.append(x)
            else:
                runs.append(cur)
                cur = [x]
        runs.append(cur)
        for run in runs:
            if len(run) < 3:
                continue
            mid = run[1:-1]
            mid_one_tall = all((x, y-1) not in comp and (x, y+1) not in comp for x in mid)
            if not mid_one_tall:
                continue
            left_x, right_x = run[0], run[-1]
            l_att = (left_x-1, y) in comp or (left_x, y-1) in comp or (left_x, y+1) in comp
            r_att = (right_x+1, y) in comp or (right_x, y-1) in comp or (right_x, y+1) in comp
            if l_att and r_att: continue
            if not l_att and not r_att: continue
            spike_len = len(run)
            mass_size = len(comp) - spike_len
            if mass_size < spike_len * 3: continue
            spikes.append((y, run[0], run[-1]))
    return spikes


def main():
    repo = Path(__file__).resolve().parents[2]
    dirs = [repo / "Run" / "Data" / "Amiga", repo / "Run" / "Data" / "AmigaTheOne"]

    counts = {"A": 0, "B": 0, "C": 0, "D": 0}
    examples = {"A": [], "B": [], "C": [], "D": []}

    for d in dirs:
        if not d.is_dir(): continue
        for p in sorted(d.glob("mapm*.map")):
            world = load_map(p)
            if world is None or world["prefix"] != "ice": continue
            tiles = world["tiles"]
            w, h = world["width"], world["height"]
            comps = find_comps(tiles, w, h)

            for comp in comps:
                # Pattern A: singleton tree
                if len(comp) == 1:
                    counts["A"] += 1
                    if len(examples["A"]) < 5:
                        cell = next(iter(comp))
                        # Check neighbor types
                        nbrs = []
                        for dy in (-1,0,1):
                            for dx in (-1,0,1):
                                if dx==0 and dy==0: continue
                                nx, ny = cell[0]+dx, cell[1]+dy
                                if 0 <= nx < w and 0 <= ny < h:
                                    nbrs.append(tiles[ny][nx] & 0x1FF)
                        examples["A"].append(f"{p.name} ({cell[0]},{cell[1]}) nbrs={nbrs}")

                # Pattern B: thin vertical spike appendage (true 1-wide column)
                spikes = find_thin_spikes(comp)
                if spikes:
                    counts["B"] += len(spikes)
                    for s in spikes:
                        if len(examples["B"]) < 8:
                            examples["B"].append(f"{p.name} col x={s[0]} y={s[1]}..{s[2]} (mass={len(comp)-(s[2]-s[1]+1)})")

                # Pattern C: 1-wide tree column at x=W-1 (continuous run of 3+, no x=W-2 trees)
                edge = w - 1
                edge_ys = sorted([y for (x, y) in comp if x == edge])
                if len(edge_ys) >= 3:
                    # find max continuous run
                    run = 1; mr = 1; rs = re_ = edge_ys[0]
                    cur_s = edge_ys[0]
                    best = (1, edge_ys[0], edge_ys[0])
                    for i in range(1, len(edge_ys)):
                        if edge_ys[i] == edge_ys[i-1] + 1:
                            run += 1
                            if run > best[0]:
                                best = (run, cur_s, edge_ys[i])
                        else:
                            run = 1
                            cur_s = edge_ys[i]
                    if best[0] >= 3:
                        # Check 1-wide: no cell at x=edge-1 in this run
                        run_one_wide = all((edge-1, y) not in comp for y in range(best[1], best[2]+1))
                        if run_one_wide:
                            counts["C"] += 1
                            if len(examples["C"]) < 5:
                                examples["C"].append(f"{p.name} y={best[1]}..{best[2]} (comp={len(comp)})")

                # Pattern D: top row at y=0 or y=1 with 3+ continuous run
                for ytop in (0, 1):
                    xs = sorted([x for (x, y) in comp if y == ytop])
                    if len(xs) < 3: continue
                    run = 1; mr = 1
                    for i in range(1, len(xs)):
                        if xs[i] == xs[i-1] + 1:
                            run += 1; mr = max(mr, run)
                        else:
                            run = 1
                    if mr >= 3:
                        counts["D"] += 1
                        if len(examples["D"]) < 5:
                            examples["D"].append(f"{p.name} y={ytop} run={mr} comp={len(comp)}")
                        break

    for k in "ABCD":
        print(f"Pattern {k}: count={counts[k]}")
        for e in examples[k]:
            print(f"   ex: {e}")
        print()


if __name__ == "__main__":
    main()
