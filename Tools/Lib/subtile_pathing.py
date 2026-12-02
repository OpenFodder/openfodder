"""HIT/BHT sub-tile route helpers for CF1 maps.

The original maps sometimes use narrow passable strips inside visually blocked
tiles. Tile-center walkability misses those routes, so this navigator searches
the 8x8 BHT terrain grid and collapses successful paths back to map tiles for
the existing audit metrics.
"""

from __future__ import annotations

from collections import deque
from functools import cached_property
from typing import Iterable

from tile_semantics import DRY_ROUTE_BLOCKING_FEATURES, ENGINE_BLOCKING_FEATURES


BLOCKING_BY_MODE = {
    "engine": ENGINE_BLOCKING_FEATURES,
    "dry": DRY_ROUTE_BLOCKING_FEATURES,
}


class SubtileNavigator:
    def __init__(self, world: dict, semantics, blocking_features: Iterable[int], mode: str):
        self.world = world
        self.semantics = semantics
        self.blocking_features = set(blocking_features)
        self.mode = mode
        self.tile_width = int(world["width"])
        self.tile_height = int(world["height"])
        self.sub_width = self.tile_width * 8
        self.sub_height = self.tile_height * 8
        self._walkable = self._build_subcell_walkable()

    @classmethod
    def from_mode(cls, world: dict, semantics, mode: str) -> "SubtileNavigator":
        if mode not in BLOCKING_BY_MODE:
            raise ValueError(f"Unknown subtile path mode: {mode}")
        return cls(world, semantics, BLOCKING_BY_MODE[mode], mode)

    def _build_subcell_walkable(self) -> list[bytearray]:
        rows = [bytearray(self.sub_width) for _ in range(self.sub_height)]
        for ty, tile_row in enumerate(self.world["tiles"]):
            for tx, raw_tile in enumerate(tile_row):
                tile_id = raw_tile & 0x1FF
                hit = self.semantics.hit(tile_id)
                if not hit or hit.primary is None:
                    self._fill_tile(rows, tx, ty, 1)
                    continue
                if hit.dual and hit.secondary is not None and hit.bht_grid:
                    for sy in range(8):
                        out = rows[ty * 8 + sy]
                        bht_row = hit.bht_grid[sy]
                        for sx in range(8):
                            feature = hit.secondary if bht_row[sx] else hit.primary
                            out[tx * 8 + sx] = 0 if feature in self.blocking_features else 1
                    continue
                self._fill_tile(rows, tx, ty, 0 if hit.primary in self.blocking_features else 1)
        return rows

    @staticmethod
    def _fill_tile(rows: list[bytearray], tx: int, ty: int, value: int) -> None:
        chunk = bytes([value]) * 8
        start = tx * 8
        end = start + 8
        for sy in range(8):
            rows[ty * 8 + sy][start:end] = chunk

    @cached_property
    def tile_walkable_grid(self) -> list[list[bool]]:
        grid: list[list[bool]] = []
        for ty in range(self.tile_height):
            row: list[bool] = []
            for tx in range(self.tile_width):
                found = False
                for sy in range(8):
                    segment = self._walkable[ty * 8 + sy][tx * 8:tx * 8 + 8]
                    if any(segment):
                        found = True
                        break
                row.append(found)
            grid.append(row)
        return grid

    def nearest_walkable(self, point: tuple[int, int] | None) -> tuple[int, int] | None:
        return self.nearest_tile(point)

    def nearest_tile(self, point: tuple[int, int] | None) -> tuple[int, int] | None:
        anchor = self._nearest_subcell(point, None)
        if anchor is None:
            return None
        return anchor[0] // 8, anchor[1] // 8

    def shortest_path(
        self,
        start: tuple[int, int] | None,
        end: tuple[int, int] | None,
        blocked: set[tuple[int, int]] | None = None,
    ) -> list[tuple[int, int]] | None:
        return self.shortest_tile_path(start, end, blocked)

    def coarse_shortest_path(
        self,
        start: tuple[int, int] | None,
        end: tuple[int, int] | None,
        blocked_tiles: set[tuple[int, int]] | None = None,
    ) -> list[tuple[int, int]] | None:
        if not start or not end:
            return None
        blocked_tiles = blocked_tiles or set()
        start_tile = self.nearest_tile(start)
        end_tile = self.nearest_tile(end)
        if start_tile is None or end_tile is None:
            return None
        if start_tile in blocked_tiles or end_tile in blocked_tiles:
            return None

        grid = self.tile_walkable_grid
        queue: deque[tuple[int, int]] = deque([start_tile])
        previous: dict[tuple[int, int], tuple[int, int] | None] = {start_tile: None}
        while queue:
            current = queue.popleft()
            if current == end_tile:
                path = [current]
                while previous[path[-1]] is not None:
                    path.append(previous[path[-1]])
                path.reverse()
                return path
            for nxt in self._tile_neighbours(current[0], current[1]):
                if nxt in previous or nxt in blocked_tiles:
                    continue
                if not grid[nxt[1]][nxt[0]]:
                    continue
                previous[nxt] = current
                queue.append(nxt)
        return None

    def shortest_tile_path(
        self,
        start: tuple[int, int] | None,
        end: tuple[int, int] | None,
        blocked_tiles: set[tuple[int, int]] | None = None,
    ) -> list[tuple[int, int]] | None:
        blocked_tiles = blocked_tiles or set()
        start_subcells = self._candidate_subcells(start, blocked_tiles)
        end_subcells = self._candidate_subcells(end, blocked_tiles)
        if not start_subcells or not end_subcells:
            return None

        sub_path = self._shortest_subcell_path(start_subcells, end_subcells, blocked_tiles)
        if not sub_path:
            return None

        tile_path: list[tuple[int, int]] = []
        previous = None
        for sx, sy in sub_path:
            tile = (sx // 8, sy // 8)
            if tile != previous:
                tile_path.append(tile)
                previous = tile
        return tile_path

    def _candidate_subcells(
        self,
        point: tuple[int, int] | None,
        blocked_tiles: set[tuple[int, int]] | None,
    ) -> list[tuple[int, int]]:
        if not point or self.sub_width <= 0 or self.sub_height <= 0:
            return []
        px = max(0, min(self.tile_width - 1, int(point[0])))
        py = max(0, min(self.tile_height - 1, int(point[1])))
        cells = self._tile_subcells(px, py, blocked_tiles)
        if cells:
            return cells
        nearest = self._nearest_subcell((px, py), blocked_tiles)
        return [nearest] if nearest else []

    def _tile_subcells(
        self,
        tx: int,
        ty: int,
        blocked_tiles: set[tuple[int, int]] | None,
    ) -> list[tuple[int, int]]:
        cells: list[tuple[int, int]] = []
        if blocked_tiles and (tx, ty) in blocked_tiles:
            return cells
        for sy in range(8):
            y = ty * 8 + sy
            for sx in range(8):
                x = tx * 8 + sx
                if self._is_walkable(x, y, blocked_tiles):
                    cells.append((x, y))
        return cells

    def _nearest_subcell(
        self,
        point: tuple[int, int] | None,
        blocked_tiles: set[tuple[int, int]] | None,
    ) -> tuple[int, int] | None:
        if not point or self.sub_width <= 0 or self.sub_height <= 0:
            return None
        px = max(0, min(self.tile_width - 1, int(point[0])))
        py = max(0, min(self.tile_height - 1, int(point[1])))
        sx = px * 8 + 4
        sy = py * 8 + 4
        if self._is_walkable(sx, sy, blocked_tiles):
            return sx, sy

        queue: deque[tuple[int, int]] = deque([(sx, sy)])
        seen = {(sx, sy)}
        while queue:
            x, y = queue.popleft()
            for nx, ny in self._sub_neighbours(x, y):
                if (nx, ny) in seen:
                    continue
                if self._is_walkable(nx, ny, blocked_tiles):
                    return nx, ny
                seen.add((nx, ny))
                queue.append((nx, ny))
        return None

    def _shortest_subcell_path(
        self,
        starts: list[tuple[int, int]],
        ends: list[tuple[int, int]],
        blocked_tiles: set[tuple[int, int]],
    ) -> list[tuple[int, int]] | None:
        end_set = set(ends)
        for start in starts:
            if start in end_set:
                return [start]

        queue: deque[tuple[int, int]] = deque(starts)
        previous: dict[tuple[int, int], tuple[int, int] | None] = {start: None for start in starts}

        while queue:
            current = queue.popleft()
            for nxt in self._sub_neighbours(current[0], current[1]):
                if nxt in previous:
                    continue
                if not self._is_walkable(nxt[0], nxt[1], blocked_tiles):
                    continue
                previous[nxt] = current
                if nxt in end_set:
                    path = [nxt]
                    while previous[path[-1]] is not None:
                        path.append(previous[path[-1]])
                    path.reverse()
                    return path
                queue.append(nxt)
        return None

    def _sub_neighbours(self, x: int, y: int):
        if x > 0:
            yield x - 1, y
        if x + 1 < self.sub_width:
            yield x + 1, y
        if y > 0:
            yield x, y - 1
        if y + 1 < self.sub_height:
            yield x, y + 1

    def _tile_neighbours(self, x: int, y: int):
        if x > 0:
            yield x - 1, y
        if x + 1 < self.tile_width:
            yield x + 1, y
        if y > 0:
            yield x, y - 1
        if y + 1 < self.tile_height:
            yield x, y + 1

    def _is_walkable(
        self,
        sx: int,
        sy: int,
        blocked_tiles: set[tuple[int, int]] | None,
    ) -> bool:
        if sx < 0 or sy < 0 or sx >= self.sub_width or sy >= self.sub_height:
            return False
        if blocked_tiles and (sx // 8, sy // 8) in blocked_tiles:
            return False
        return bool(self._walkable[sy][sx])
