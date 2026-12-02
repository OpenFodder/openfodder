"""Compare executable-generated acceptance artifacts without running generation."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path


def read_artifacts(directory):
    artifacts = {}
    for path in directory.glob("*.mapgen.json"):
        metadata = json.loads(path.read_text(encoding="utf-8-sig"))
        context = metadata.get("context") or {}
        live = context.get("liveValidation") or {}
        if not context.get("materialized") or live.get("ok") is not True or live.get("skipped"):
            raise ValueError(f"Not normally accepted: {path}")
        stem = path.name.removesuffix(".mapgen.json")
        hashes = {}
        for extension, key in ((".map", "map"), (".spt", "sprites")):
            hashes[key] = hashlib.sha256((directory / (stem + extension)).read_bytes()).hexdigest()
            if hashes[key] != metadata["replay"]["outputs"][key]:
                raise ValueError(f"Artifact hash mismatch: {path} ({key})")
        attempts = context["retry"]["attempts"]
        stages = defaultdict(int)
        for attempt in attempts:
            for timing in attempt.get("timings") or []:
                if timing.get("root"):
                    stages[timing["label"]] += timing["ms"]
        artifacts[stem] = {
            "hashes": hashes,
            "selectedSeed": context["selectedSeed"],
            "attemptSeeds": [attempt["seed"] for attempt in attempts],
            "attemptMs": sum(attempt["elapsedMs"] for attempt in attempts),
            "stages": dict(stages),
        }
    return artifacts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    args = parser.parse_args()
    baseline = read_artifacts(args.baseline)
    candidate = read_artifacts(args.candidate)
    rows = []
    for name in sorted(baseline.keys() & candidate.keys()):
        before, after = baseline[name], candidate[name]
        same_output = before["hashes"] == after["hashes"]
        same_attempts = before["attemptSeeds"] == after["attemptSeeds"]
        same_seed = before["selectedSeed"] == after["selectedSeed"]
        rows.append({
            "name": name, "identicalOutputs": same_output,
            "sameAttemptSeeds": same_attempts, "sameSelectedSeed": same_seed,
            "beforeMs": before["attemptMs"], "afterMs": after["attemptMs"],
            "reductionPercent": 100 * (1 - after["attemptMs"] / max(1, before["attemptMs"])),
            "stagesBefore": before["stages"], "stagesAfter": after["stages"],
        })
    missing = sorted(baseline.keys() - candidate.keys())
    report = {"baseline": str(args.baseline), "candidate": str(args.candidate),
              "missing": missing, "maps": rows}
    (args.candidate / "performance-comparison.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = ["Generation performance and output parity", "",
             "Times cover all generation attempts. They exclude process startup and artifact publication.",
             "A single run is sensitive to machine load; consult stage timings and repeated measurements.", "",
             "| Map | Before (s) | After (s) | Reduction | Identical map/sprites |",
             "|---|---:|---:|---:|---|"]
    for row in rows:
        lines.append(f"| {row['name']} | {row['beforeMs']/1000:.2f} | {row['afterMs']/1000:.2f} | "
                     f"{row['reductionPercent']:.1f}% | {row['identicalOutputs']} |")
    (args.candidate / "performance-comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    failures = [row["name"] for row in rows if not (
        row["identicalOutputs"] and row["sameAttemptSeeds"] and row["sameSelectedSeed"])]
    if not rows or missing or failures:
        raise SystemExit(f"Parity failed: missing={missing}; changed={failures}")
    print(f"All {len(rows)} map/sprite pairs, selected seeds, and attempt seed sequences match.")


if __name__ == "__main__":
    main()
