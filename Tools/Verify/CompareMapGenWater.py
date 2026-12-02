"""Compare water silhouettes in executable-saved maps, independently of trees.

Read-only: generation must use RegenerateRandomMap.ps1. Masks use authored
visual classes, excluding quicksand, then normalize to 96x96 for comparison.
"""
from __future__ import annotations

import argparse
import hashlib
import itertools
import json
from pathlib import Path
import statistics
import sys

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Lib"))
from cf1_loader import load_map
from tile_semantics import build_semantics


def read_cases(folder: Path) -> list[dict]:
    cases = []
    for path in sorted(folder.glob("*.mapgen.json")):
        name = path.name.removesuffix(".mapgen.json")
        context = json.loads(path.read_text(encoding="utf-8-sig"))["context"]
        data = load_map(folder / (name + ".map"))
        semantics = build_semantics(data["prefix"], data["sub_variant"])
        pixels = []
        for row in data["tiles"]:
            for tile in row:
                tile &= 511
                source = semantics.visual_sources.get(tile, "")
                pixels.append(255 if semantics.visual_class(tile) == "water" and "quicksand" not in source else 0)
        mask = Image.new("L", (data["width"], data["height"]))
        mask.putdata(pixels)
        normalized = mask.resize((96, 96), Image.Resampling.NEAREST).tobytes()
        cases.append(dict(name=name, profile=context["profile"], style=context.get("visualComposition"),
            requestedSeed=context["requestedSeed"], selectedSeed=context["selectedSeed"],
            width=data["width"], height=data["height"], waterFraction=sum(pixels)/(255*len(pixels)),
            maskSha256=hashlib.sha256(normalized).hexdigest(),
            cells={i for i, value in enumerate(normalized) if value}, mask=mask))
    return cases


def groups(cases: list[dict]) -> list[dict]:
    grouped = {}
    for case in cases:
        grouped.setdefault((case["profile"], case["requestedSeed"]), []).append(case)
    result = []
    for (profile, seed), batch in sorted(grouped.items()):
        if len({case["style"] for case in batch}) < 2:
            continue
        pairs = []
        for a, b in itertools.combinations(batch, 2):
            union = a["cells"] | b["cells"]
            overlap = len(a["cells"] & b["cells"]) / len(union) if union else 1.0
            pairs.append(dict(a=a["name"], b=b["name"], waterIoU=round(overlap, 4),
                sameSelectedSeed=a["selectedSeed"] == b["selectedSeed"]))
        result.append(dict(profile=profile, requestedSeed=seed, maps=len(batch),
            uniqueWaterMasks=len({case["maskSha256"] for case in batch}),
            meanWaterIoU=round(statistics.mean(pair["waterIoU"] for pair in pairs), 4),
            maxWaterIoU=max(pair["waterIoU"] for pair in pairs), pairs=pairs))
    return result


def write_sheet(cases: list[dict], group: dict, path: Path) -> None:
    batch = [c for c in cases if c["profile"] == group["profile"] and c["requestedSeed"] == group["requestedSeed"]]
    sheet = Image.new("RGB", (960, 255*((len(batch)+2)//3)), "#182028")
    draw = ImageDraw.Draw(sheet)
    for index, case in enumerate(batch):
        mask = case["mask"].resize((300, 210), Image.Resampling.NEAREST)
        panel = Image.new("RGB", mask.size, "#88976a")
        panel.paste("#1e91cf", mask=mask)
        x, y = index%3*320, index//3*255
        sheet.paste(panel, (x+10, y))
        draw.text((x+10, y+214), case["style"] or case["name"], fill="white")
        draw.text((x+10, y+231), f"water {case['waterFraction']:.0%}; selected seed {case['selectedSeed']}", fill="white")
    sheet.save(path)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--before", type=Path)
    parser.add_argument("--output-directory", type=Path, required=True)
    args = parser.parse_args()
    args.output_directory.mkdir(parents=True, exist_ok=True)
    report = {"method": "Water-mask IoU on normalized 96x96 saved-tile grids; 0 disjoint, 1 identical. Quicksand excluded. This measures water placement, not aesthetic quality."}
    for label, folder in (("after", args.directory), ("before", args.before)):
        if folder is None:
            continue
        cases = read_cases(folder)
        if not cases:
            raise SystemExit(f"No saved maps found in {folder}")
        comparisons = groups(cases)
        report[label] = dict(maps=len(cases), groups=comparisons,
            cases=[{key: value for key, value in case.items() if key not in ("cells", "mask")} for case in cases])
        for group in comparisons:
            write_sheet(cases, group, args.output_directory / f"{label}-{group['profile']}-{group['requestedSeed']}.png")
        print(label, json.dumps([{k: v for k, v in group.items() if k != "pairs"} for group in comparisons]))
    (args.output_directory / "water-comparison.json").write_text(json.dumps(report, indent=2)+"\n", encoding="utf-8")


if __name__ == "__main__":
    main()
