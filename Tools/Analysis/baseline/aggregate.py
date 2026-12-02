#!/usr/bin/env python3
"""Aggregate per-stage timings across the 15 profiled runs.

Per-stage costs are summed across all entries that share the label (a single
generation often runs Render.Smoothing 3-5x; sub-stages are also re-issued).
Output is grouped by label, with mean/median/max across seeds.
"""
import json
import os
import statistics
import sys
from collections import defaultdict

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), 'runs'))
INDEX = os.path.join(ROOT, 'index.json')


def load_index():
    with open(INDEX, encoding='utf-8-sig') as f:
        return json.load(f)


def find_timings(o):
    if isinstance(o, dict):
        if 'timings' in o and isinstance(o['timings'], list):
            return o['timings']
        for v in o.values():
            r = find_timings(v)
            if r is not None:
                return r
    elif isinstance(o, list):
        for v in o:
            r = find_timings(v)
            if r is not None:
                return r
    return None


def per_run_label_totals(ctx_path):
    """Return dict {label: total_ms_across_all_calls_in_this_run, '__TOTAL__': sum}."""
    with open(ctx_path, encoding='utf-8-sig') as f:
        m = json.load(f)
    timings = find_timings(m)
    if not timings:
        return None, m.get('retry')
    totals = defaultdict(int)
    for e in timings:
        totals[e['label']] += int(e['ms'])
    totals['__TOTAL__'] = sum(int(e['ms']) for e in timings)
    return totals, m.get('retry')


def attempts_summary(retry):
    if not retry:
        return None
    attempts = retry.get('attempts') or []
    return {
        'totalAttempts': retry.get('totalAttempts'),
        'selectedAttempt': retry.get('selectedAttempt'),
        'sumElapsedMs': sum(int(a.get('elapsedMs') or 0) for a in attempts),
        'okCount': sum(1 for a in attempts if a.get('ok')),
        'rejected': [{'attempt': a['attempt'], 'elapsed': a['elapsedMs'], 'reasons': a.get('reasons') or []} for a in attempts if not a.get('ok')],
    }


def main():
    idx = load_index()
    by_terrain = defaultdict(list)  # terrain -> list of (seed, totals, walls, attempts_summary)

    for run in idx:
        terrain = run['terrain']
        seed = run['seed']
        wall = run['wallMs']
        ctx = run.get('contextJson')
        if not ctx or not os.path.exists(ctx):
            print(f"  MISSING CTX: {terrain} seed={seed}")
            continue
        totals, retry = per_run_label_totals(ctx)
        attempts = attempts_summary(retry)
        if totals is None:
            print(f"  NO TIMINGS in dump: {terrain} seed={seed} wall={wall}ms attempts={attempts}")
            continue
        by_terrain[terrain].append((seed, totals, wall, attempts))

    # Aggregate per terrain.
    overall = defaultdict(lambda: defaultdict(list))  # terrain -> label -> [ms across seeds]
    overall_walls = defaultdict(list)
    overall_timed_total = defaultdict(list)
    overall_attempt_walls = defaultdict(list)

    for terrain, runs in by_terrain.items():
        for seed, totals, wall, attempts in runs:
            overall_walls[terrain].append(wall)
            overall_timed_total[terrain].append(totals['__TOTAL__'])
            if attempts:
                overall_attempt_walls[terrain].append(attempts['sumElapsedMs'])
            for label, ms in totals.items():
                if label == '__TOTAL__':
                    continue
                overall[terrain][label].append(ms)

    print('=' * 90)
    print('Per-terrain wall-clock summary')
    print('=' * 90)
    for terrain in sorted(by_terrain):
        walls = overall_walls[terrain]
        timed = overall_timed_total[terrain]
        a_sum = overall_attempt_walls[terrain]
        n = len(walls)
        print(f'\n[{terrain}] n={n} seeds')
        print(f'  wall:                 mean={int(statistics.mean(walls))} ms  median={int(statistics.median(walls))} ms  max={max(walls)} ms')
        if timed:
            print(f'  timed (winning attempt only): mean={int(statistics.mean(timed))} ms  median={int(statistics.median(timed))} ms')
        if a_sum:
            print(f'  sum(attempts.elapsedMs):       mean={int(statistics.mean(a_sum))} ms  median={int(statistics.median(a_sum))} ms')
            print(f'  rejected-attempt overhead:     mean={int(statistics.mean(a_sum) - statistics.mean(timed))} ms')

    print('\n' + '=' * 90)
    print('Top 25 stage labels per terrain (mean ms across seeds, winning-attempt only)')
    print('=' * 90)
    for terrain in sorted(by_terrain):
        labels = overall[terrain]
        rows = []
        for label, msl in labels.items():
            # Pad to len = number of seeds with this terrain having timings; if missing, treat as 0
            n_seeds = len(by_terrain[terrain])
            padded = msl + [0] * (n_seeds - len(msl))
            rows.append((label, statistics.mean(padded), statistics.median(padded), max(padded), len(msl)))
        rows.sort(key=lambda r: -r[1])
        print(f'\n[{terrain}]  total_mean(timed)={int(statistics.mean(overall_timed_total[terrain]))} ms')
        print('  {:<48}  {:>7}  {:>7}  {:>7}  {:>4}'.format('label', 'mean', 'median', 'max', 'n'))
        for label, mean, med, mx, n in rows[:30]:
            print(f'  {label:<48}  {int(mean):>7}  {int(med):>7}  {int(mx):>7}  {n:>4}')

    # Also produce a cross-terrain summary
    print('\n' + '=' * 90)
    print('Cross-terrain top labels (sum mean across all 3 terrains)')
    print('=' * 90)
    union = defaultdict(float)
    for terrain in by_terrain:
        for label, msl in overall[terrain].items():
            n_seeds = len(by_terrain[terrain])
            padded = msl + [0] * (n_seeds - len(msl))
            union[label] += statistics.mean(padded)
    top = sorted(union.items(), key=lambda r: -r[1])
    print('  {:<48}  {:>10}'.format('label', 'sum_mean_ms'))
    for label, total in top[:30]:
        print(f'  {label:<48}  {int(total):>10}')


if __name__ == '__main__':
    main()
