#!/usr/bin/env python3
"""Composite CF1 structure sprites and a bird animation frame onto a map PNG.

The map PNG renderer intentionally renders only the tile layer. CF1 stores
building roofs and animated doors in the neighbouring .spt file, so a flat
presentation render otherwise shows incomplete buildings.
Birds use the matching army sheet, shared by both jungle sub-tilesets.
"""

from __future__ import annotations

import argparse
import struct
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


@dataclass(frozen=True)
class SheetFrame:
    offset: int
    columns: int
    rows: int
    mod_x: int = 0
    mod_y: int = 0

    @property
    def width(self) -> int:
        # Amiga Video_Draw_8 treats columns as one more than the count of
        # 16-pixel words to draw.
        return (self.columns - 1) * 16


# Static initial-state structure sprites from Sprite_Core.cpp and
# SpriteData_Amiga.hpp. All live in <terrain>copt.lbm (eGFX_IN_GAME2).
STRUCTURE_FRAMES = {
    13: SheetFrame(1938, 3, 16),  # Shrub; used as the ice-hut roof
    15: SheetFrame(2744, 3, 12),  # BuildingRoof -> sheet 0x91
    20: SheetFrame(5970, 2, 15),  # BuildingDoor -> sheet 0x99
    25: SheetFrame(5972, 2, 15),  # BuildingDoor_Hut -> sheet 0x9B
    37: SheetFrame(2578, 2, 13),  # GrenadeBox -> sheet 0xC2
    38: SheetFrame(2580, 2, 13),  # RocketBox -> sheet 0xC3
    74: SheetFrame(5972, 2, 15),  # Door_Civilian -> sheet 0x9B
    75: SheetFrame(5972, 2, 15),  # Door_Civilian_Fast -> sheet 0x9B
    76: SheetFrame(5972, 2, 15),  # Door_Civilian_Spear -> sheet 0x9B
    88: SheetFrame(6572, 2, 13),  # BunkerDoor_HeavyExplosionOnly -> sheet 0xE0
    90: SheetFrame(5972, 2, 15),  # Door_Civilian_Rescue -> sheet 0x9B
    100: SheetFrame(6572, 2, 13), # Reinforced heavy-explosion bunker door uses the same sheet
}

# Representative flight frames from SpriteData_Amiga.hpp sheets 0xD3/0xD4.
# Birds draw above terrain and structures in the engine.
BIRD_FRAMES = {
    66: SheetFrame(11212, 2, 14),
    67: SheetFrame(11224, 2, 14),
}


def read_chunks(data: bytes):
    if data[:4] != b"FORM" or data[8:12] != b"ILBM":
        raise ValueError("not an ILBM FORM")
    end = min(len(data), 8 + struct.unpack_from(">I", data, 4)[0])
    pos = 12
    while pos + 8 <= end:
        name = data[pos : pos + 4]
        size = struct.unpack_from(">I", data, pos + 4)[0]
        start = pos + 8
        yield name, data[start : start + size]
        pos = start + size + (size & 1)


def byterun1_row(source: bytes, pos: int, size: int) -> tuple[bytes, int]:
    out = bytearray()
    while len(out) < size:
        control = struct.unpack_from("b", source, pos)[0]
        pos += 1
        if 0 <= control <= 127:
            count = control + 1
            out.extend(source[pos : pos + count])
            pos += count
        elif -127 <= control <= -1:
            count = 1 - control
            out.extend(source[pos : pos + 1] * count)
            pos += 1
        # -128 is a no-op.
    if len(out) != size:
        raise ValueError("invalid ByteRun1 row")
    return bytes(out), pos


def decode_ilbm(path: Path) -> tuple[list[bytearray], list[tuple[int, int, int]]]:
    chunks = dict(read_chunks(path.read_bytes()))
    bmhd = chunks.get(b"BMHD")
    body = chunks.get(b"BODY")
    if bmhd is None or body is None or len(bmhd) < 20:
        raise ValueError(f"{path}: missing ILBM BMHD/BODY")

    width, height = struct.unpack_from(">HH", bmhd, 0)
    planes = bmhd[8]
    compression = bmhd[10]
    row_bytes = ((width + 15) // 16) * 2
    plane_rows = [[b""] * height for _ in range(planes)]
    pos = 0
    for y in range(height):
        for plane in range(planes):
            if compression == 0:
                row = body[pos : pos + row_bytes]
                pos += row_bytes
            elif compression == 1:
                row, pos = byterun1_row(body, pos, row_bytes)
            else:
                raise ValueError(f"{path}: unsupported ILBM compression {compression}")
            plane_rows[plane][y] = row

    # Match OpenFodder DecodeIFF's plane-major allocation.
    plane_data = [bytearray().join(rows) for rows in plane_rows]
    cmap = chunks.get(b"CMAP", b"")
    palette = [tuple(cmap[i : i + 3]) for i in range(0, len(cmap) - 2, 3)]
    return plane_data, palette


def extract_frame(
    planes: list[bytearray],
    palette: list[tuple[int, int, int]],
    frame: SheetFrame,
    sheet_width: int = 320,
) -> Image.Image:
    stride = sheet_width // 8
    width = frame.width
    rgba = Image.new("RGBA", (width, frame.rows), (0, 0, 0, 0))
    pixels = rgba.load()
    for y in range(frame.rows):
        for x in range(width):
            byte_index = frame.offset + y * stride + x // 8
            bit = 0x80 >> (x & 7)
            colour = 0
            for plane_index, plane in enumerate(planes):
                if plane[byte_index] & bit:
                    colour |= 1 << plane_index
            if colour:
                rgb = palette[colour] if colour < len(palette) else (255, 0, 255)
                pixels[x, y] = (*rgb, 255)
    return rgba


def read_spt(path: Path):
    data = path.read_bytes()
    if len(data) % 10:
        raise ValueError(f"{path}: CF1 SPT size is not a multiple of 10")
    for offset in range(0, len(data), 10):
        _direction, _ignored, x, y, sprite_type = struct.unpack_from(">5H", data, offset)
        yield x, y, sprite_type


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--png", required=True, type=Path)
    parser.add_argument("--spt", required=True, type=Path)
    parser.add_argument("--copt", required=True, type=Path)
    parser.add_argument("--army", type=Path, help="bird sheet (default: sibling <terrain>army.lbm)")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--scale", type=int, default=1)
    parser.add_argument(
        "--sprite-types",
        help="comma-separated SPT types to include (default: all supported types)",
    )
    args = parser.parse_args()
    if args.scale < 1:
        parser.error("--scale must be at least 1")

    output = args.output or args.png
    canvas = Image.open(args.png).convert("RGBA")
    planes, palette = decode_ilbm(args.copt)
    frames = {}
    for sprite_type, frame in STRUCTURE_FRAMES.items():
        image = extract_frame(planes, palette, frame)
        if args.scale != 1:
            image = image.resize(
                (image.width * args.scale, image.height * args.scale),
                Image.Resampling.NEAREST,
            )
        frames[sprite_type] = image

    specs = dict(STRUCTURE_FRAMES)
    enabled = set(STRUCTURE_FRAMES) | set(BIRD_FRAMES)
    if args.sprite_types:
        enabled = {int(value) for value in args.sprite_types.split(",")}

    sprites = list(read_spt(args.spt))
    if any(t in BIRD_FRAMES and t in enabled for _, _, t in sprites):
        army = args.army or args.copt.with_name(args.copt.name.replace("copt.lbm", "army.lbm"))
        bird_planes, bird_palette = decode_ilbm(army)
        for sprite_type, frame in BIRD_FRAMES.items():
            image = extract_frame(bird_planes, bird_palette, frame)
            frames[sprite_type] = image.resize(
                (image.width * args.scale, image.height * args.scale), Image.Resampling.NEAREST)
        specs.update(BIRD_FRAMES)

    count = 0
    for stored_x, stored_y, sprite_type in sorted(sprites, key=lambda s: s[2] in BIRD_FRAMES):
        if sprite_type not in enabled:
            continue
        frame = specs.get(sprite_type)
        if frame is None:
            continue
        # Original.cpp loads X with +16. Sprite_Draw_Frame anchors sprites at
        # their bottom edge, adding another +16 after subtracting row count.
        x = (stored_x + 16 + frame.mod_x) * args.scale
        y = (stored_y - frame.rows + 16 + frame.mod_y) * args.scale
        canvas.alpha_composite(frames[sprite_type], (x, y))
        count += 1

    output.parent.mkdir(parents=True, exist_ok=True)
    canvas.convert("RGB").save(output)
    print(f"composited={count} output={output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
