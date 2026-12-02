"""Summarize a completed TerrainRange native artifact batch.

Reader-only: this tool consumes saved CF1 maps, sidecars and manifests. It
never invokes the generator or renderer. The final input must contain 120
accepted maps; an optional before16 directory supports a bounded hash/change
comparison against corresponding final requests.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "Tools" / "Verify"))
import CompareMissionLayouts as compare  # noqa: E402


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows(folder: Path, require_cases: bool = False) -> list[dict]:
    sidecars = sorted(folder.glob("*.mapgen.json"))
    if not sidecars:
        raise ValueError(f"no sidecars in {folder}")
    cases_path = folder / "cases.json"
    cases = {}
    if cases_path.is_file():
        raw_cases = read(cases_path)
        if not isinstance(raw_cases, list):
            raise ValueError(f"cases.json must be a list: {cases_path}")
        cases = {str(x.get("name")): x for x in raw_cases if isinstance(x, dict)}
    elif require_cases:
        raise ValueError(f"missing cases.json: {cases_path}")
    output = []
    for sidecar in sidecars:
        stem = sidecar.name.removesuffix(".mapgen.json")
        map_path, spt_path = folder / f"{stem}.map", folder / f"{stem}.spt"
        if not map_path.is_file() or not spt_path.is_file():
            raise ValueError(f"missing map/spt for {stem}")
        data = read(sidecar)
        ctx = data.get("context") or {}
        if not ctx.get("materialized") or not (ctx.get("liveValidation") or {}).get("ok"):
            raise ValueError(f"unaccepted map: {stem}")
        attempts = (data.get("retry") or {}).get("attempts") or []
        if not attempts or any(not isinstance(a.get("elapsedMs"), (int, float)) for a in attempts):
            raise ValueError(f"missing retry timing: {stem}")
        world = compare._tv.record(map_path)
        if not world:
            raise ValueError(f"invalid terrain map: {map_path}")
        case = cases.get(stem, {})
        actual = {"profile": ctx.get("profile"), "seed": ctx.get("requestedSeed"),
                  "size": (data.get("random") or {}).get("mapSize")}
        for key in ("profile", "size", "seed"):
            if case.get(key) is not None and actual[key] != case[key]:
                raise ValueError(f"case/{key} mismatch: {stem}")
        output.append({"name": stem, "map": map_path, "spt": spt_path,
                       "mapSha256": sha(map_path), "sptSha256": sha(spt_path),
                       "profile": ctx.get("profile") or case.get("profile"),
                       "size": case.get("size", ctx.get("size")),
                       "composition": ctx.get("visualComposition") or ctx.get("compositionVariant"),
                       "landscape": ctx.get("compositionVariant") or
                           (ctx.get("regionalPlan") or {}).get("landscape") or "(none)",
                       "requestedSeed": ctx.get("requestedSeed", case.get("seed")),
                       "selectedSeed": ctx.get("selectedSeed"),
                       "cohort": case.get("cohort"),
                       "attempts": len(attempts),
                       "retrySeeds": [a.get("seed") for a in attempts],
                       "elapsedMs": sum(float(a["elapsedMs"]) for a in attempts),
                       "retryAttempts": attempts,
                       "fractions": world["fractions"], "terrain": world,
                       "context": ctx})
    if require_cases:
        if len(cases) != 120 or len(output) != 120 or set(cases) != {x["name"] for x in output}:
            raise ValueError("cases.json and final artifacts must contain the same 120 requests")
        if any(x.get("error") for x in cases.values()):
            raise ValueError("cases.json contains rejected requests")
        if Counter(x.get("profile") for x in output) != Counter({"grammar_beach": 40, "grammar_ice": 40, "grammar_jungle": 40}):
            raise ValueError("final requests are not balanced 40 per biome")
    return output


def coverage(items: list[dict]) -> dict:
    result = {}
    for biome in ("Beach", "Ice", "Jungle"):
        group = [x for x in items if x["terrain"]["biome"] == biome]
        if not group:
            continue
        keys = sorted({key for x in group for key in x["fractions"]})
        result[biome] = {key: {"mean": round(statistics.mean(x["fractions"].get(key, 0) for x in group), 6),
                               "min": round(min(x["fractions"].get(key, 0) for x in group), 6),
                               "max": round(max(x["fractions"].get(key, 0) for x in group), 6)}
                        for key in keys}
    return result


def nearest_means(items: list[dict]) -> dict:
    result = {}
    for biome in ("Beach", "Ice", "Jungle"):
        group = [x for x in items if x["terrain"]["biome"] == biome]
        distances = []
        for row in group:
            peers = [other for other in group if other is not row]
            if peers:
                distances.append(min(compare.terrain_distance(row["terrain"]["grid8x8"], other["terrain"]["grid8x8"]) for other in peers))
        if distances:
            result[biome] = round(statistics.mean(distances), 6)
    return result


def canonical() -> dict:
    valid = []
    rejected = []
    for path in sorted((ROOT / "Run" / "Data" / "Amiga").glob("mapm*.map")):
        record = compare._tv.record(path)
        if record:
            valid.append(record)
        else:
            rejected.append(path.name)
    return {"count": len(valid), "rejected": rejected,
            "coverage": coverage([{"terrain": x, "fractions": x["fractions"]} for x in valid])}


def source_check(folder: Path) -> dict:
    manifest = folder / "sources.json"
    if not manifest.is_file():
        raise ValueError(f"missing sources.json: {manifest}")
    entries = read(manifest)
    actual_paths = {p.resolve() for p in (ROOT / "Run" / "Scripts" / "MapGen").rglob("*.js")}
    if actual_paths != {(ROOT / item["path"]).resolve() for item in entries}:
        raise ValueError("source manifest does not cover the current runtime files")
    failures = []
    for item in entries:
        path = ROOT / item["path"]
        if not path.is_file() or sha(path).lower() != str(item["sha256"]).lower():
            failures.append(item.get("path"))
    if failures:
        raise ValueError("source hash mismatch: " + ", ".join(failures))
    executable = None
    replay = folder / "replay.json"
    if replay.is_file():
        executable = (read(replay).get("executable") or {}).get("sha256")
    if executable is None:
        sidecars = sorted(folder.glob("*.mapgen.json"))
        if sidecars:
            executable = ((read(sidecars[0]).get("replay") or {}).get("executable") or {}).get("sha256")
    return {"count": len(entries), "entries": entries, "manifestSha256": sha(manifest),
            "executableSha256": executable, "verified": True}


def before_compare(before_dir: Path | None, final: list[dict]) -> dict | None:
    if before_dir is None:
        return None
    before = rows(before_dir)
    left, right = {x["name"]: x for x in before}, {x["name"]: x for x in final}
    names = sorted(set(left) & set(right))
    if len(before) != 16 or len(names) != 16:
        raise ValueError("before16 must contain exactly the same 16 requests")
    for name in names:
        for key in ("requestedSeed", "profile", "size"):
            if left[name].get(key) != right[name].get(key):
                raise ValueError(f"before16/final request mismatch {name}: {key}")
    changed, unchanged = [], []
    for name in names:
        record = {"name": name, "mapChanged": left[name]["mapSha256"] != right[name]["mapSha256"],
                  "sptChanged": left[name]["sptSha256"] != right[name]["sptSha256"]}
        (changed if record["mapChanged"] or record["sptChanged"] else unchanged).append(record)
    return {"beforeMaps": len(before), "matched": len(names), "changed": changed, "unchanged": unchanged}


def verification(folder: Path) -> dict:
    suites = {}
    for name, expected in (("contracts", 3), ("VisualFixtures", 21), ("LegacyFixtures", 6)):
        pairs = []
        for path in sorted((folder / name).glob("*-Jit.map")):
            stem = path.name.removesuffix("-Jit.map")
            hashes = {}
            for extension in (".map", ".spt"):
                jit = folder / name / (stem + "-Jit" + extension)
                interpreter = folder / name / (stem + "-Interpreter" + extension)
                if sha(jit) != sha(interpreter):
                    raise ValueError(f"native parity failure: {name}/{stem}{extension}")
                hashes[extension] = sha(jit)
            pairs.append({"name": stem, "hashes": hashes})
        if len(pairs) != expected:
            raise ValueError(f"expected {expected} native pairs in {name}, got {len(pairs)}")
        suites[name] = pairs
    audit = read(folder / "Audit" / "audit.json")
    if len(audit) != 120:
        raise ValueError("expected 120 audited saved maps")
    findings = Counter(f["severity"] for m in audit for f in m["findings"])
    if findings.get("error", 0):
        raise ValueError("definite saved-tile audit errors remain")
    return {"nativeParity": suites, "audit": dict(findings),
            "contractReports": {p.name: read(p) for p in sorted((folder / "contracts").glob("*.contracts.json"))},
            "legacyUnchanged": read(folder / "legacy-unchanged.json")}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-directory", type=Path,
                        default=ROOT / "MapDumps" / "TerrainRange" / "verified120")
    parser.add_argument("--before16-directory", type=Path)
    parser.add_argument("--verification-directory", type=Path)
    args = parser.parse_args()
    final = rows(args.input_directory.resolve(), require_cases=True)
    if len(final) != 120:
        raise ValueError(f"expected exactly 120 final maps, found {len(final)}")
    jungle = [x for x in final if x["terrain"]["biome"] == "Jungle"]
    report = {"schema": 1, "readOnly": True, "maps": len(final),
              "coverage": coverage(final), "nearestTerrainMeans": nearest_means(final),
              "canonicalOriginals": canonical(),
              "landscapeFrequencies": {biome: dict(Counter(x["landscape"] for x in final
                    if x["terrain"]["biome"] == biome)) for biome in ("Beach", "Ice", "Jungle")},
              "profileFrequencies": dict(Counter(x["profile"] or "(missing)" for x in final)),
              "visualCompositionFrequencies": dict(Counter(x["composition"] or "(missing)" for x in final)),
              "dryJungleUnder2PercentWater": sum(x["fractions"].get("water", 0) < 0.02 for x in jungle),
              "jungleCliffMaps": sum(x["fractions"].get("cliff", 0) > 0 for x in jungle),
              "timing": {"medianMs": statistics.median(x["elapsedMs"] for x in final),
                         "p95Ms": sorted(x["elapsedMs"] for x in final)[114],
                         "maxMs": max(x["elapsedMs"] for x in final),
                         "firstAttemptMaps": sum(x["attempts"] == 1 for x in final),
                         "under2000ms": sum(x["elapsedMs"] < 2000 for x in final)},
              "sources": source_check(args.input_directory.resolve()),
              "before16": before_compare(args.before16_directory.resolve() if args.before16_directory else None, final),
              "requests": [{k: x[k] for k in ("name", "profile", "size", "landscape", "composition", "requestedSeed", "selectedSeed", "cohort", "attempts", "retrySeeds", "retryAttempts", "elapsedMs", "mapSha256", "sptSha256", "fractions")} for x in final]}
    old_path = ROOT / "Tools" / "Verify" / "Baselines" / "VisualCompositions-2026-09-21.json"
    if args.verification_directory:
        report["verification"] = verification(args.verification_directory.resolve())
    if old_path.is_file():
        old = read(old_path)
        old_combined = ((old.get("comparison") or {}).get("combined") or {})
        report["previousBaselineComparison"] = {
            "terrainNearestMeans": {"previous": (old_combined.get("terrain") or {}).get("after"),
                                     "current": report["nearestTerrainMeans"]},
            "coverage": {"previous": ((old.get("finalTileClassCoverage") or {}).get("after")),
                         "current": report["coverage"]}}
        previous = ((old.get("finalTileClassCoverage") or {}).get("after") or {})
        deltas = {}
        for biome, classes in report["coverage"].items():
            if biome not in previous:
                continue
            deltas[biome] = {}
            for key, stats in classes.items():
                prior = previous[biome].get(key, {}).get("mean")
                if isinstance(prior, (int, float)):
                    deltas[biome][key] = round(stats["mean"] - prior, 6)
        report["previousBaselineComparison"]["coverageMeanDelta"] = deltas
    output = ROOT / "Tools" / "Verify" / "Baselines" / "TerrainRange-2026-09-21.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"maps": report["maps"], "output": str(output),
                      "dryJungle": report["dryJungleUnder2PercentWater"]}, indent=2))


if __name__ == "__main__":
    main()
