"""Create representative close-ups for recurring saved-map audit findings.

Review evidence stays separate from severity: this tool never suppresses a rule
or rewrites map tiles. Prefer different maps when sampling a repeated join.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from functools import lru_cache
from html import escape
import json
from pathlib import Path

from PIL import Image, ImageDraw

from MapVisualAudit import group_findings


@lru_cache(maxsize=4)
def preview(path: str) -> Image.Image:
    with Image.open(Path(path).with_suffix(".png")) as image:
        return image.convert("RGB")


def select_samples(samples: list[dict], count: int) -> list[dict]:
    selected = []
    maps = set()
    for sample in samples:
        if sample["mapPath"] not in maps:
            selected.append(sample)
            maps.add(sample["mapPath"])
        if len(selected) == count:
            return selected
    for sample in samples:
        if sample not in selected:
            selected.append(sample)
        if len(selected) == count:
            break
    return selected


def build(audit: Path, output: Path, per_atlas: int, samples_per_group: int) -> dict:
    results = json.loads(audit.read_text(encoding="utf-8-sig"))
    groups = group_findings(results, sample_limit=sum(len(r["findings"]) for r in results))["groups"]
    chosen = defaultdict(list)
    for group in groups:
        if group["classification"] == "observed_in_corpus":
            continue
        if len(chosen[group["atlas"]]) < per_atlas:
            chosen[group["atlas"]].append(group)
    output.mkdir(parents=True, exist_ok=True)
    page = ['<!doctype html><meta charset="utf-8"><title>Recurring terrain joins</title>',
        '<style>body{background:#16212b;color:#eee;font:15px system-ui;max-width:1200px;margin:2rem auto}img{max-width:100%;image-rendering:pixelated}a{color:#8cf}</style>',
        '<h1>Recurring terrain joins</h1><p>Priority samples from unexpected audit groups. Magenta marks the reported tile. The atlas, direction and tile IDs identify each group. A sample review does not certify every occurrence.</p>']
    reviewed = []
    for atlas, batch in sorted(chosen.items()):
        sheet = Image.new("RGB", (samples_per_group*240, len(batch)*194), "#16212b")
        draw = ImageDraw.Draw(sheet)
        for row, group in enumerate(batch):
            samples = select_samples(group["samples"], samples_per_group)
            entry = {k: v for k, v in group.items() if k not in ("maps", "samples")}
            entry["samples"] = samples
            reviewed.append(entry)
            for col, sample in enumerate(samples):
                image = preview(sample["mapPath"])
                x, y = sample["x"]*16, sample["y"]*16
                left, top = max(0, min(image.width-144, x-64)), max(0, min(image.height-144, y-64))
                crop = image.crop((left, top, left+144, top+144))
                ImageDraw.Draw(crop).rectangle((x-left, y-top, x-left+15, y-top+15), outline="#ff00ff")
                px, py = col*240, row*194
                sheet.paste(crop, (px, py))
                draw.text((px, py+145), f"{group['tiles']} {group.get('direction','')} / {group['count']} joins", fill="white")
                draw.text((px, py+161), sample["map"].removesuffix(".map"), fill="white")
                draw.text((px, py+177), f"({sample['x']}, {sample['y']})", fill="white")
        name = atlas.replace("/", "-").replace("\\", "-")+".png"
        sheet.save(output/name)
        page.append(f'<h2>{escape(atlas)}</h2><a href="{escape(name)}"><img src="{escape(name)}"></a>')
    report = dict(groups=len(reviewed), representedFindings=sum(g["count"] for g in reviewed),
        samples=sum(len(g["samples"]) for g in reviewed), review=reviewed)
    (output/"groups.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")
    (output/"index.html").write_text("\n".join(page), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("audit", type=Path)
    parser.add_argument("--output-directory", type=Path, required=True)
    parser.add_argument("--groups-per-atlas", type=int, default=12)
    parser.add_argument("--samples-per-group", type=int, default=2)
    args = parser.parse_args()
    if args.groups_per_atlas < 1 or args.samples_per_group < 1:
        parser.error("group and sample limits must be positive")
    report = build(args.audit, args.output_directory, args.groups_per_atlas, args.samples_per_group)
    print(json.dumps({k:v for k,v in report.items() if k != "review"}))


if __name__ == "__main__":
    main()
