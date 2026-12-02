"""Read TreeRcaCounters from mapgen.json and classify the layer/render
disagreement on a per-seed basis.

Procedure (slice 0 of [[mapgen_layer_architecture_gap]] fix):
  1. With Run/mapgen_treerca.flag enabled, regen the seeds in question.
  2. mapgen.json now contains `context.treeRcaCounters` with per-branch totals
     for cells that entered CellChar with owner==TREE && blocked==1.
  3. This probe aggregates the counters per seed (and across a corpus) and
     prints a Case A/B/C/D classification:

       Case A — most owner==TREE cells reach `blockedFallback->tree` and ALREADY
                return tree at line 97. Bug is downstream (FixCharMap or shape-
                prune passes eat them). Slice 1 = different fix entirely.

       Case B — most cells eaten by IsWetGroundCell / IsBankGroundCell / forced-
                Bank / wetGround / coast / bank / riverBank branches. Trees
                were authored too close to water; fix in Repair authoring layer.

       Case C — most cells reach the END of CellChar with blocked==0 (i.e. they
                hit the `fallback->ground` line because SmoothBlockedMaskPass
                cleared blocked). Bug is in IceCharMap; fix is the 1-line
                positive-selector branch.

       Case D — distribution is mixed (5%+ in 3+ branches). No single fix.
                Defer; design Composite stage proper.

Run: python Tools/Probes/TreeRcaAudit.py [--dir DIR] [--prefix ice_]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve()
REPO = HERE.parents[2]


# Branch buckets, in CellChar order, mapped to a Case classification target.
# Each branch is tagged with which Case dominates if this branch is dominant.
# A bucket score of "demote-to-water-side" => Case B.
# A bucket score of "fallback-but-blocked-cleared" => Case C.
# Etc.

CASE_A_BRANCHES = {
    "blockedFallback->tree",       # cells reach fallback and ARE returned as tree;
                                   # but final rendered count is still 0 ⇒ downstream eats them
    "structureContextCover->tree",
    "perimeterCover->tree",
}

CASE_B_BRANCHES = {
    "water->water",
    "keepClearWater->wet",
    "wetGround->wet",
    "keepClearWet->wet",
    "riverBankGround->bank",
    "bankGround->bank",
    "forcedBank->bank",
    "coast->path",
    "pathIceEdge->wet",
}

CASE_C_BRANCHES = {
    "fallback->ground",
    "occupied->ground",          # cells where blocked got cleared and they hit "occupied" or fall through
    "treeApron->ground",
    "terrainEdge->path",
}

CASE_STRUCTURE_BRANCHES = {       # owner-priority demotions; intentional, not bugs
    "ownerOverTree->ground",
    "structureMaterial",
    "structureGround->ground",
    "keepClear->ground",
    "cliff->ground",
    "cliffTopApron->ground",
    "cliffFootApron->ground",
    "crossing->path",
    "pathEarly->path",
    "pathLate->path",
}


def _read_meta(path: Path) -> dict | None:
    try:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        return json.loads(text)
    except (OSError, json.JSONDecodeError):
        return None


def per_seed_counts(meta_path: Path) -> dict | None:
    meta = _read_meta(meta_path)
    if meta is None:
        return None
    rca = (meta.get("context") or {}).get("treeRcaCounters")
    if rca is None:
        return None
    return rca


def classify(by_branch: dict, total: int) -> tuple[str, str]:
    """Return (case_letter, narrative). total is sum across by_branch."""
    if total == 0:
        return ("?", "no owner==TREE cells observed")

    case_a = sum(by_branch.get(b, 0) for b in CASE_A_BRANCHES)
    case_b = sum(by_branch.get(b, 0) for b in CASE_B_BRANCHES)
    case_c = sum(by_branch.get(b, 0) for b in CASE_C_BRANCHES)
    case_struct = sum(by_branch.get(b, 0) for b in CASE_STRUCTURE_BRANCHES)

    # Subtract case_struct from total — those are intentional demotions
    # (owner > TREE) and not part of the layer/render disagreement.
    contestable = total - case_struct
    if contestable <= 0:
        return ("S", "all owner==TREE cells were re-claimed by higher-priority owners; not a bug")

    pct_a = case_a / contestable
    pct_b = case_b / contestable
    pct_c = case_c / contestable

    # Case D = no single bucket dominates
    if max(pct_a, pct_b, pct_c) < 0.50:
        narrative = (
            f"distribution mixed (A={pct_a:.0%} B={pct_b:.0%} C={pct_c:.0%}); "
            f"no single fix targets >50% of cells"
        )
        return ("D", narrative)

    if pct_a >= pct_b and pct_a >= pct_c:
        narrative = (
            f"{pct_a:.0%} of cells return tree from CellChar but disappear downstream "
            f"(FixCharMap / shape-prune passes). Fix is downstream of CellChar."
        )
        return ("A", narrative)
    if pct_b >= pct_a and pct_b >= pct_c:
        narrative = (
            f"{pct_b:.0%} of cells demoted by water/bank/coast/wet branches. "
            f"Trees authored too close to water; fix in Repair.GrowTreesToTarget."
        )
        return ("B", narrative)
    narrative = (
        f"{pct_c:.0%} of cells reach the end of CellChar with blocked cleared; "
        f"the line-97 fallback is dead-coded for these. 1-line positive-selector "
        f"branch in IceCharMap.CellChar will route them to Chars.tree."
    )
    return ("C", narrative)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dir",
        default=str(REPO / "MapDumps" / "TreeRca"),
        help="dir of .mapgen.json files to audit",
    )
    parser.add_argument(
        "--prefix",
        default="ice_",
        help="filename prefix to match",
    )
    parser.add_argument(
        "--by-seed",
        action="store_true",
        help="also print per-seed branch breakdown (default: corpus aggregate only)",
    )
    args = parser.parse_args()

    sweep_dir = Path(args.dir)
    if not sweep_dir.is_dir():
        print(f"sweep dir not found: {sweep_dir}", file=sys.stderr)
        sys.exit(2)

    aggregated = Counter()
    n_with_data = 0
    per_seed_records: list[dict] = []
    for meta_path in sorted(sweep_dir.glob(f"{args.prefix}*.mapgen.json")):
        seed_match = re.fullmatch(rf"{re.escape(args.prefix)}(\d+)", meta_path.stem.replace(".mapgen", ""))
        if not seed_match:
            continue
        seed = seed_match.group(1)
        rca = per_seed_counts(meta_path)
        if rca is None:
            continue
        by_branch = rca.get("byBranch") or {}
        total = rca.get("ownerTreeAndBlockedAtEntry", 0)
        if total <= 0:
            continue
        n_with_data += 1
        for k, v in by_branch.items():
            aggregated[k] += v
        case, why = classify(by_branch, total)
        per_seed_records.append({
            "seed": seed,
            "total": total,
            "case": case,
            "why": why,
        })

    if n_with_data == 0:
        print("(no seeds with treeRcaCounters; was the flag set?)", file=sys.stderr)
        sys.exit(1)

    if args.by_seed:
        print(f"{'seed':>10}  {'total':>6}  {'case':>4}  why")
        for r in per_seed_records:
            print(f"  {r['seed']:>8}  {r['total']:>6}  {r['case']:>4}  {r['why']}")
        print()

    # Stage demotion analysis: compare tree-char counts across stages and
    # identify the largest-deltal-loser stage.
    stage_drops = Counter()
    n_with_stages = 0
    for meta_path in sorted(sweep_dir.glob(f"{args.prefix}*.mapgen.json")):
        rca = per_seed_counts(meta_path)
        if not rca:
            continue
        stages = rca.get("charMapStages") or []
        if len(stages) < 2:
            continue
        n_with_stages += 1
        for i in range(1, len(stages)):
            prev = stages[i - 1]
            curr = stages[i]
            delta = (curr.get("treeChars", 0) or 0) - (prev.get("treeChars", 0) or 0)
            if delta < 0:
                stage_drops[curr["stage"]] += -delta
            elif delta > 0:
                stage_drops[curr["stage"] + " [+]"] += delta  # additions tracked separately
    if stage_drops and n_with_stages:
        total_drops = sum(v for k, v in stage_drops.items() if not k.endswith(" [+]"))
        print(f"Stage demotion analysis across {n_with_stages} seed(s); {total_drops} total tree-char drops:")
        print()
        print(f"  {'count':>7}  {'pct':>5}  stage")
        for stage, drop in stage_drops.most_common():
            if stage.endswith(" [+]"):
                continue
            pct = (drop / total_drops * 100) if total_drops else 0
            print(f"  {drop:>7}  {pct:>4.1f}%  {stage}")
        # Additions
        adds = [(s, c) for s, c in stage_drops.items() if s.endswith(" [+]")]
        if adds:
            print()
            print(f"  Tree-char ADDITIONS (stages that ADD trees):")
            for stage, count in sorted(adds, key=lambda x: -x[1]):
                print(f"  {count:>7}  +     {stage[:-4]}")
        print()

    # SmoothCharMap sub-stage analysis (if present).
    smooth_drops = Counter()
    n_with_smooth = 0
    for meta_path in sorted(sweep_dir.glob(f"{args.prefix}*.mapgen.json")):
        rca = per_seed_counts(meta_path)
        if not rca:
            continue
        smooth_stages = rca.get("smoothStages") or []
        if len(smooth_stages) < 2:
            continue
        n_with_smooth += 1
        for i in range(1, len(smooth_stages)):
            prev = smooth_stages[i - 1]
            curr = smooth_stages[i]
            delta = (curr.get("treeChars", 0) or 0) - (prev.get("treeChars", 0) or 0)
            if delta < 0:
                smooth_drops[curr["stage"]] += -delta
            elif delta > 0:
                smooth_drops[curr["stage"] + " [+]"] += delta
    if smooth_drops and n_with_smooth:
        total_smooth = sum(v for k, v in smooth_drops.items() if not k.endswith(" [+]"))
        print(f"SmoothCharMap sub-stage analysis across {n_with_smooth} seed(s); {total_smooth} drops within Smooth:")
        print()
        for stage, drop in smooth_drops.most_common():
            if stage.endswith(" [+]"):
                continue
            pct = (drop / total_smooth * 100) if total_smooth else 0
            print(f"  {drop:>7}  {pct:>4.1f}%  {stage}")
        adds = [(s, c) for s, c in smooth_drops.items() if s.endswith(" [+]")]
        if adds:
            print()
            print(f"  ADDITIONS within Smooth:")
            for stage, count in sorted(adds, key=lambda x: -x[1]):
                print(f"  {count:>7}  +     {stage[:-4]}")
        print()

    total_aggregated = sum(aggregated.values())
    print(f"Aggregate across {n_with_data} seed(s); {total_aggregated} owner==TREE && blocked==1 cells observed:")
    print()
    print(f"  {'count':>7}  {'pct':>5}  branch")
    for branch, count in aggregated.most_common():
        pct = (count / total_aggregated * 100) if total_aggregated else 0
        print(f"  {count:>7}  {pct:>4.1f}%  {branch}")
    print()
    case, why = classify(dict(aggregated), total_aggregated)
    print(f"  Corpus classification: Case {case}")
    print(f"  {why}")


if __name__ == "__main__":
    main()
