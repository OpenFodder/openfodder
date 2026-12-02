"""Summarise executable-produced benchmark artifacts; never evaluates MapGen JS."""
import argparse
from collections import Counter, defaultdict
import json
import math
from pathlib import Path


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def percentile(values, fraction):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * fraction) - 1)] if ordered else None


def load_runs(directory):
    rows = read_json(directory / "runs.json")
    for row in rows:
        suffix = ".mapgen.json" if row["ok"] else ".failure.json"
        path = directory / (row["name"] + suffix)
        artifact = read_json(path) if path.exists() else {}
        # Native early failures can publish a failure artifact with no context
        # (or a null retry object). Keep the failed run visible while treating
        # its timing/attempt details as unavailable.
        context = artifact.get("context") or {}
        retry = context.get("retry") or {}
        attempts = retry.get("attempts") or []
        row["attempts"] = len(attempts)
        row["generationMs"] = sum(a["elapsedMs"] for a in attempts) if attempts and all(isinstance(a.get("elapsedMs"), (int, float)) for a in attempts) else None
        row["firstAttemptOk"] = bool(row["ok"] and len(attempts) == 1)
        row["rejections"] = [reason for a in attempts if not a.get("ok") for reason in a.get("reasons", [])]
        row["rejectionKinds"] = [kind for a in attempts if not a.get("ok")
                                 for kind in sorted({r.split(":", 1)[0] for r in a.get("reasons", [])})]
        row["repairs"] = [repair for a in attempts for repair in a.get("localRepairs", [])]
        row["stages"] = {}
        for attempt in attempts:
            for timing in attempt.get("timings", []):
                label = timing["label"]
                row["stages"][label] = row["stages"].get(label, 0) + timing.get("selfMs", 0)
    return rows


def summary(rows):
    times = [r["generationMs"] for r in rows if r["generationMs"] is not None]
    return dict(cases=len(rows), accepted=sum(r["ok"] for r in rows),
                firstAttempt=sum(r["firstAttemptOk"] for r in rows),
                attempts=sum(r["attempts"] for r in rows),
                p50Ms=percentile(times, .5), p95Ms=percentile(times, .95),
                maxMs=max(times, default=None), measured=len(times))


def write_summary(path, rows, total, regressions, budget_issues,
                  max_slowdown_percent, max_p95_ms, fail_on_regression):
    """Write a small portable result suitable for durable benchmark history."""
    payload = {
        "schemaVersion": 1,
        "summary": total,
        "regression": {
            "failed": bool(regressions),
            "passed": not regressions,
            "issues": regressions,
            "failOnRegression": bool(fail_on_regression),
            "maxSlowdownPercent": max_slowdown_percent,
            "maxP95Ms": max_p95_ms,
        },
        "budget": {
            "passed": not budget_issues,
            "issues": budget_issues,
            "maxP95Ms": max_p95_ms,
        },
        "cases": [
            {
                "name": row["name"],
                "inputs": {
                    "profile": row["profile"],
                    "size": row["size"],
                    "seed": row["seed"],
                    "runtime": row.get("runtime"),
                },
                "acceptance": bool(row["ok"]),
                "attempts": row["attempts"],
                "generationMs": row["generationMs"],
                "rejectionKinds": sorted(set(row["rejectionKinds"])),
            }
            for row in sorted(rows, key=lambda item: item["name"])
        ],
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n",
                    encoding="utf-8")


def seconds(value):
    return f"{value / 1000:.2f}s" if value is not None else "unavailable"


def report(directory, compare=None, max_slowdown_percent=25, max_p95_ms=0,
           fail_on_regression=False, summary_path=None):
    rows = load_runs(directory)
    total = summary(rows)
    regressions = []
    budget_issues = []
    if (max_p95_ms or compare) and not rows:
        budget_issues.append("no benchmark cases; cannot verify the timing budget")
    if (max_p95_ms or compare) and total["measured"] != total["cases"]:
        budget_issues.append("missing generation timings; cannot verify the complete timing budget")
    if max_p95_ms and total["p95Ms"] is not None and total["p95Ms"] > max_p95_ms:
        budget_issues.append(f"generation p95 {total['p95Ms']}ms exceeds {max_p95_ms}ms budget")
    regressions.extend(budget_issues)
    lines = ["# Map generator seed benchmark", "",
             "Generation time includes all attempts, including rejected attempts. Wall time also includes process startup and artifact publication. Missing timings are excluded, never treated as zero.", "",
             f"Accepted **{total['accepted']}/{total['cases']}**, first attempt **{total['firstAttempt']}/{total['cases']}**, total attempts **{total['attempts']}**.", "",
             "| Profile / size | Accepted | First attempt | Attempts | Gen p50 | Gen p95 | Gen max | Wall p95 |",
             "|---|---:|---:|---:|---:|---:|---:|---:|"]
    groups = defaultdict(list)
    for row in rows:
        groups[row["profile"] + " / " + row["size"]].append(row)
    for key, group in [("ALL", rows), *sorted(groups.items())]:
        s = summary(group)
        lines.append(f"| {key} | {s['accepted']}/{s['cases']} | {s['firstAttempt']}/{s['cases']} | {s['attempts']} | {seconds(s['p50Ms'])} | {seconds(s['p95Ms'])} | {seconds(s['maxMs'])} | {seconds(percentile([r['wallMs'] for r in group], .95))} |")
    reasons = Counter(reason for r in rows for reason in r["rejectionKinds"])
    lines += ["", "## Rejection reasons", "", "| Reason | Attempt occurrences |", "|---|---:|"]
    lines += [f"| {reason} | {count} |" for reason, count in reasons.most_common()]
    stages = Counter()
    for row in rows:
        stages.update(row["stages"])
    lines += ["", "## Largest measured stage costs (self time across all attempts)", "", "| Stage | Time |", "|---|---:|"]
    lines += [f"| {stage} | {seconds(ms)} |" for stage, ms in stages.most_common(15)]
    lines += ["", "## Cases", "", "| Case | Accepted | Attempts | Generation | Wall | Local repairs |", "|---|---|---:|---:|---:|---:|"]
    lines += [f"| {r['name']} | {r['ok']} | {r['attempts']} | {seconds(r['generationMs'])} | {seconds(r['wallMs'])} | {len(r['repairs'])} |" for r in rows]
    if compare:
        previous = {r["name"]: r for r in load_runs(compare)}
        if set(previous) != {r["name"] for r in rows}:
            raise ValueError("Comparison requires the same profile/size/seed cases")
        before = summary(list(previous.values()))
        if before["measured"] != before["cases"]:
            issue = "baseline has missing generation timings; cannot verify the comparison"
            budget_issues.append(issue)
            regressions.append(issue)
        lines += ["", "## Matched before / after", "", "| Metric | Before | After |", "|---|---:|---:|"]
        for metric in ("accepted", "firstAttempt", "attempts", "p50Ms", "p95Ms", "maxMs"):
            a, b = before[metric], total[metric]
            lines.append(f"| {metric} | {seconds(a) if metric.endswith('Ms') else a} | {seconds(b) if metric.endswith('Ms') else b} |")
        acceptance_regressions = [r["name"] for r in rows if previous[r["name"]]["ok"] and not r["ok"]]
        regressions.extend("acceptance: " + name for name in acceptance_regressions)
        if total["attempts"] > before["attempts"]:
            regressions.append(f"attempts increased: {before['attempts']} -> {total['attempts']}")
        for metric in ("p50Ms", "p95Ms"):
            old, new = before[metric], total[metric]
            if old is not None and new is not None and new > old * (1 + max_slowdown_percent / 100):
                regressions.append(f"{metric} increased beyond {max_slowdown_percent}%: {old} -> {new}")
        lines += ["", "Acceptance regressions: " + (", ".join(acceptance_regressions) or "none") + "."]
        lines += ["", "| Case | Attempts before / after | Generation before / after |", "|---|---:|---:|"]
        for row in rows:
            old = previous[row["name"]]
            lines.append(f"| {row['name']} | {old['attempts']} / {row['attempts']} | {seconds(old['generationMs'])} / {seconds(row['generationMs'])} |")
    lines += ["", "## Regression checks", "",
              "Timing thresholds are sensitive to machine load; use repeated matched runs for comparisons.", ""]
    lines += ["- " + issue for issue in regressions] or ["No regressions flagged."]
    (directory / "benchmark.json").write_text(json.dumps(dict(summary=total, regressions=regressions, runs=rows), indent=2) + "\n", encoding="utf-8")
    (directory / "benchmark.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    if summary_path:
        write_summary(summary_path, rows, total, regressions, budget_issues,
                      max_slowdown_percent, max_p95_ms, fail_on_regression)
    print(f"Accepted {total['accepted']}/{total['cases']}; first attempt {total['firstAttempt']}/{total['cases']}; generation p50 {seconds(total['p50Ms'])}, p95 {seconds(total['p95Ms'])}, max {seconds(total['maxMs'])}")
    print(directory / "benchmark.md")
    return 1 if fail_on_regression and regressions else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--compare", type=Path)
    parser.add_argument("--max-slowdown-percent", type=float, default=25)
    parser.add_argument("--max-p95-ms", type=int, default=0)
    parser.add_argument("--fail-on-regression", action="store_true")
    parser.add_argument("--summary-path", type=Path,
                        help="Optional durable path for a compact JSON summary")
    args = parser.parse_args()
    if args.max_slowdown_percent < 0 or args.max_p95_ms < 0:
        parser.error("Regression thresholds must be nonnegative")
    raise SystemExit(report(args.directory, args.compare, args.max_slowdown_percent,
                            args.max_p95_ms, args.fail_on_regression, args.summary_path))
