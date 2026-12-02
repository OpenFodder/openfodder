"""Build a read-only HTML gallery from already-rendered native map artifacts.

The tool never invokes the generator or renderer. It validates each
``.mapgen.json``/``.map``/``.spt``/``.png`` quartet, decodes PNGs with Pillow,
and writes thumbnails/contact sheets plus an escaped metadata index.
"""
from __future__ import annotations

import argparse
import html
import json
import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


SIZES = {"small": 0, "normal": 1, "large": 2, "xl": 3}


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def metadata(path: Path) -> dict:
    data = read(path)
    context = data.get("context") or {}
    retry = data.get("retry") or context.get("retry") or {}
    attempts = retry.get("totalAttempts")
    if attempts is None:
        attempts = len(retry.get("attempts") or [])
    elapsed = sum(float(a.get("elapsedMs", 0)) for a in retry.get("attempts", [])
                  if isinstance(a, dict))
    return {
        "stem": path.name.removesuffix(".mapgen.json"),
        "profile": context.get("profile") or data.get("profile") or "unknown",
        "size": context.get("size") or data.get("size") or "",
        "seed": context.get("requestedSeed", context.get("selectedSeed", data.get("seed"))),
        "composition": context.get("visualComposition") or context.get("compositionVariant") or "",
        "surface": context.get("surfaceDetail") or {},
        "mission": ((context.get("missionLayout") or {}).get("kind") or
                    (context.get("grammarPlan") or {}).get("missionKind") or ""),
        "liveValid": bool(context.get("materialized") and
                           (context.get("liveValidation") or {}).get("ok")),
        "attempts": attempts,
        "elapsedMs": elapsed,
        "width": context.get("width"),
        "height": context.get("height"),
    }


def collect(input_dir: Path) -> list[dict]:
    if not input_dir.is_dir():
        raise ValueError(f"input directory does not exist: {input_dir}")
    rows = []
    cases_path = input_dir / "cases.json"
    cases = {}
    if cases_path.is_file():
        raw_cases = read(cases_path)
        if not isinstance(raw_cases, list):
            raise ValueError(f"cases.json must contain a list: {cases_path}")
        cases = {str(case.get("name")): case for case in raw_cases if isinstance(case, dict)}
    for sidecar in sorted(input_dir.glob("*.mapgen.json")):
        stem = sidecar.name.removesuffix(".mapgen.json")
        paths = {"sidecar": sidecar, "map": input_dir / f"{stem}.map",
                 "spt": input_dir / f"{stem}.spt", "png": input_dir / f"{stem}.png"}
        missing = [str(p) for p in paths.values() if not p.is_file()]
        if missing:
            raise ValueError(f"{stem}: missing artifact(s): {', '.join(missing)}")
        newest_source = max(p.stat().st_mtime for key, p in paths.items() if key != "png")
        if paths["png"].stat().st_mtime < newest_source:
            raise ValueError(f"{stem}: PNG is older than its map/sidecar")
        try:
            with Image.open(paths["png"]) as image:
                image.verify()
        except Exception as exc:  # Pillow raises several format-specific errors.
            raise ValueError(f"{stem}: invalid PNG: {exc}") from exc
        row = metadata(sidecar)
        case = cases.get(stem, {})
        for field in ("profile", "size", "seed"):
            if not row[field] and case.get(field) is not None:
                row[field] = case[field]
        row.update(paths)
        rows.append(row)
    if not rows:
        raise ValueError(f"no .mapgen.json files found in {input_dir}")
    rows.sort(key=lambda r: (r["profile"], SIZES.get(str(r["size"]).lower(), 99), r["stem"]))
    return rows


def thumb(source: Path, target: Path, width: int = 240, height: int = 180) -> None:
    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((width, height), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", (width, height), "#101820")
        canvas.paste(image, ((width - image.width) // 2, (height - image.height) // 2))
        canvas.save(target, "PNG")


def contact(rows: list[dict], target: Path) -> None:
    columns, cell_w, cell_h = 5, 260, 220
    rows_count = int(math.ceil(len(rows) / columns))
    sheet = Image.new("RGB", (columns * cell_w, rows_count * cell_h), "#0b1117")
    draw = ImageDraw.Draw(sheet)
    for index, row in enumerate(rows):
        x, y = (index % columns) * cell_w, (index // columns) * cell_h
        with Image.open(row["png"]) as image:
            image = image.convert("RGB")
            image.thumbnail((240, 178), Image.Resampling.LANCZOS)
            sheet.paste(image, (x + (cell_w - image.width) // 2, y + 2))
        label = f'{row["stem"]}\n{row["size"]} | {row["composition"] or "(none)"}'
        draw.multiline_text((x + 6, y + 183), label, fill="#f2f4f8", spacing=1)
    sheet.save(target, "PNG")


def build(input_dir: Path, output_dir: Path) -> None:
    rows = collect(input_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    thumbs = output_dir / "thumbs"
    contacts = output_dir / "contacts"
    full = output_dir / "full"
    thumbs.mkdir(exist_ok=True)
    contacts.mkdir(exist_ok=True)
    full.mkdir(exist_ok=True)
    rendered = []
    for row in rows:
        thumbnail = thumbs / f'{row["stem"]}.png'
        thumb(row["png"], thumbnail)
        full_path = full / row["png"].name
        full_path.write_bytes(row["png"].read_bytes())
        row["full"] = full_path
        rendered.append((row, thumbnail))

    groups = {}
    for row, _ in rendered:
        groups.setdefault(row["profile"], []).append(row)
    contact_links = []
    for profile, group in sorted(groups.items()):
        for offset in range(0, len(group), 20):
            page = group[offset:offset + 20]
            name = f'{profile}-{offset // 20 + 1:02d}.png'
            contact(page, contacts / name)
            contact_links.append((profile, name, page))

    table = []
    for row, thumbnail in rendered:
        rel_png = Path("full") / row["png"].name
        rel_thumb = Path("thumbs") / thumbnail.name
        surface = row["surface"]
        surface_text = f'{surface.get("tiles", 0)} tiles / {surface.get("stamps", 0)} stamps / {surface.get("style") or "(none)"}'
        table.append("<tr>" + "".join([
            f'<td><a href="{html.escape(rel_png.as_posix())}"><img src="{html.escape(rel_thumb.as_posix())}" alt="{html.escape(row["stem"])}"></a></td>',
            f'<td>{html.escape(row["stem"])}</td>', f'<td>{html.escape(str(row["profile"]))}</td>',
            f'<td>{html.escape(str(row["size"]))} ({row["width"]}×{row["height"]})</td>',
            f'<td>{html.escape(str(row["seed"]))}</td>', f'<td>{html.escape(str(row["composition"] or "(none)"))}</td>',
            f'<td>{html.escape(row["mission"] or "(none)")}</td>',
            f'<td>{html.escape(surface_text)}</td>', f'<td>{row["attempts"]}</td>', f'<td>{row["elapsedMs"]:.0f}</td>',
            f'<td>{"yes" if row["liveValid"] else "no"}</td>'
        ]) + "</tr>")
    contacts_html = "".join(f'<li>{html.escape(profile)}: <a href="contacts/{html.escape(name)}">{html.escape(name)}</a></li>' for profile, name, _ in contact_links)
    page = """<!doctype html><meta charset="utf-8"><title>MapGen appearance gallery</title>
<style>body{font:14px sans-serif;background:#111;color:#eee}table{border-collapse:collapse}td,th{padding:5px;border:1px solid #555}img{width:120px;background:#222}a{color:#8cf}</style>
<h1>MapGen appearance gallery</h1><p>Native-saved maps: %d. “Live valid” reflects the sidecar materialization/liveValidation fields when present; it is not independently revalidated here.</p>
<h2>Contact sheets</h2><ul>%s</ul><table><tr><th>Preview</th><th>Map</th><th>Profile</th><th>Size</th><th>Seed</th><th>Composition</th><th>Mission</th><th>Surface detail</th><th>Attempts</th><th>Elapsed ms</th><th>Live valid</th></tr>%s</table>
""" % (len(rows), contacts_html, "".join(table))
    (output_dir / "index.html").write_text(page, encoding="utf-8")
    (output_dir / "metadata.json").write_text(json.dumps(rows, default=str, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-directory", required=True, type=Path)
    parser.add_argument("--output-directory", required=True, type=Path)
    args = parser.parse_args()
    build(args.input_directory.resolve(), args.output_directory.resolve())


if __name__ == "__main__":
    main()
