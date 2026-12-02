"""Report variety, final pacing, and complete retry cost of accepted artifacts.

Reads executable output only; does not evaluate generator JS or modify maps.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics


def summarize(root: Path) -> dict:
    accepted, excluded = [], []
    for path in sorted(root.rglob("*.mapgen.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            context = data.get("context") or {}
            live = context.get("liveValidation") or {}
            if not context.get("materialized") or live.get("ok") is not True or live.get("skipped"):
                raise ValueError("not an accepted, normally validated artifact")
            hashes = (data.get("replay") or {}).get("outputs") or {}
            for suffix, key in ((".map", "map"), (".spt", "sprites")):
                artifact = path.with_name(path.name.removesuffix(".mapgen.json") + suffix)
                if hashlib.sha256(artifact.read_bytes()).hexdigest() != hashes.get(key):
                    raise ValueError(f"{key} does not match manifest")
            retry = context.get("retry") or {}
            attempts = retry.get("attempts") or []
            pacing = context.get("screenPacing") or {}
            use = context.get("gameplayUtilization") or {}
            regions = (live.get("counts") or {}).get("encounterRegions") or {}
            pickup = (live.get("counts") or {}).get("livePickupMapUse") or {}
            accepted.append({
                "artifact": str(path.relative_to(root)),
                "profile": context.get("profile"), "concept": context.get("concept"),
                "fallback": context.get("conceptFallback"),
                "seed": context.get("requestedSeed"), "selectedSeed": context.get("selectedSeed"),
                "fingerprint": retry.get("selectedFingerprintKey"),
                "attempts": len(attempts), "totalAttemptMs": sum(a.get("elapsedMs", 0) for a in attempts),
                "liveAttemptMs": sum(a.get("materializationElapsedMs", 0) for a in attempts),
                "rejectionStages": [a.get("stage", "plan") for a in attempts if not a.get("ok")],
                "routeDeadFraction": pacing.get("routeDeadFraction"),
                "routeQuietFraction": pacing.get("routeQuietFraction"),
                "meaningfulSideRoutes": use.get("meaningfulSideRoutes"),
                "routeScreenFraction": use.get("routeScreenFraction"),
                "encounterTravelTiles": regions.get("travelLengths", []),
                "rewardedDetours": pickup.get("actualDetours"),
                "structureRender": context.get("structureRender"),
            })
        except (OSError, ValueError, TypeError) as error:
            excluded.append({"artifact": str(path.relative_to(root)), "reason": str(error)})
    times = sorted(row["totalAttemptMs"] for row in accepted)
    return {
        "schema": "accepted_map_quality_v1", "acceptedCount": len(accepted),
        "concepts": dict(Counter(row["concept"] or row["profile"] for row in accepted)),
        "uniqueFingerprints": len({row["fingerprint"] for row in accepted if row["fingerprint"]}),
        "missingFingerprints": sum(not row["fingerprint"] for row in accepted),
        "fallbackCount": sum(bool(row["fallback"]) for row in accepted),
        "rejectionStages": dict(Counter(stage for row in accepted for stage in row["rejectionStages"])),
        "attemptTimeMs": {"p50": statistics.median(times) if times else None,
                          "p95": times[min(len(times)-1, int(len(times)*.95))] if times else None},
        "maps": accepted, "excluded": excluded,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    report = summarize(args.directory)
    (args.directory / "accepted-quality.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    lines = [f"Accepted maps: {report['acceptedCount']}; unique fingerprints: {report['uniqueFingerprints']}.",
             "", "Timings include failed attempts and final materialization; nested stage timings are not added together.",
             "", "| Artifact | Attempts | Total seconds | Route quiet fraction | Useful side routes | Rewarded detours |",
             "|---|---:|---:|---:|---:|---:|"]
    for row in report["maps"]:
        lines.append(f"| {row['artifact']} | {row['attempts']} | {row['totalAttemptMs']/1000:.2f} | "
                     f"{row['routeQuietFraction']} | {row['meaningfulSideRoutes']} | {row['rewardedDetours']} |")
    lines += ["", "Concept counts: " + json.dumps(report["concepts"]),
              "", f"Excluded artifacts: {len(report['excluded'])}; see JSON for reasons.",
              "", "Travel lengths measure tiles, not combat time. Evaluate encounter pacing in gameplay before changing thresholds."]
    (args.directory / "accepted-quality.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"accepted={report['acceptedCount']} excluded={len(report['excluded'])}")


if __name__ == "__main__":
    main()
