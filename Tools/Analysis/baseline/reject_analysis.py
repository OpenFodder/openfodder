#!/usr/bin/env python3
"""How much wall time is spent on rejected attempts vs accepted, and grouped by reason?"""
import json
import os
from collections import Counter, defaultdict

ROOT = os.path.normpath(os.path.join(os.path.dirname(__file__), 'runs'))
INDEX = os.path.join(ROOT, 'index.json')

with open(INDEX, encoding='utf-8-sig') as f:
    idx = json.load(f)

per_terrain_acc = defaultdict(lambda: {'wall': 0, 'attempt_total': 0, 'rejected_total': 0, 'accepted_total': 0,
                                        'reasons_ms': Counter(), 'count': 0, 'late_render_blocked_ms': 0})

# Reasons that don't depend on Render output — could be checked earlier
EARLY_CHECKABLE_REASONS = {
    'connectivity_node_unreachable',  # walkability is a property of blocked layer, set during Terrain stage
    'campaign_route_site_plan_failed',
    'campaign_route_site_not_route_planned',
    'campaign_route_site_anchor_missing',
    'campaign_route_site_not_materialized',
    'tree_coverage_too_high',           # char-map only
    'tree_coverage_too_low',
    'rendered_tree_tiles_too_low',     # rendered tree tiles -> can compute from char map
    'final_route_neck_fraction_too_low',
    'final_route_neck_run_too_short',
    'final_route_median_width_too_high',
    'route_neck_run_too_short',
    'route_exposure_too_high',
    'route_exposed_run_too_long',
    'cliff_helicopter_missing',         # placement-time check
    'connectivity_root_missing',
    'final_route_median_width_too_low',
}

for run in idx:
    if not run.get('contextJson') or not os.path.exists(run['contextJson']):
        continue
    with open(run['contextJson'], encoding='utf-8-sig') as f:
        m = json.load(f)
    retry = m.get('retry') or {}
    attempts = retry.get('attempts') or []
    terrain = run['terrain']
    acc = per_terrain_acc[terrain]
    acc['count'] += 1
    acc['wall'] += run['wallMs']
    for a in attempts:
        ms = int(a.get('elapsedMs') or 0)
        acc['attempt_total'] += ms
        if a.get('ok'):
            acc['accepted_total'] += ms
        else:
            acc['rejected_total'] += ms
            for reason in (a.get('reasons') or []):
                if isinstance(reason, str):
                    key = reason.split(':')[0]
                    acc['reasons_ms'][key] += ms / max(1, len(a.get('reasons') or [reason]))
                    if key in EARLY_CHECKABLE_REASONS:
                        acc['late_render_blocked_ms'] += ms / max(1, len(a.get('reasons') or [reason]))

print('='*90)
print('Rejected-attempt overhead by terrain (5 seeds each)')
print('='*90)
total_wall = 0
total_rejected = 0
total_late = 0
for t in sorted(per_terrain_acc):
    a = per_terrain_acc[t]
    total_wall += a['wall']
    total_rejected += a['rejected_total']
    total_late += a['late_render_blocked_ms']
    pct_rej = 100 * a['rejected_total'] / max(1, a['wall'])
    pct_late = 100 * a['late_render_blocked_ms'] / max(1, a['wall'])
    print(f"\n[{t}] n={a['count']}  wall={a['wall']}ms  attempts_total={a['attempt_total']}ms")
    print(f"  rejected={a['rejected_total']}ms ({pct_rej:.0f}% of wall)  accepted={a['accepted_total']}ms")
    print(f"  late-render-blocked rejections: {int(a['late_render_blocked_ms'])}ms ({pct_late:.0f}% of wall)")
    print(f"  reasons (ms attributed):")
    for reason, ms in a['reasons_ms'].most_common(10):
        marker = ' [PRE-RENDER-CHECKABLE]' if reason in EARLY_CHECKABLE_REASONS else ''
        print(f"    {reason:<40}  {int(ms):>6} ms{marker}")

print('\n' + '='*90)
pct_rej_all = 100 * total_rejected / max(1, total_wall)
pct_late_all = 100 * total_late / max(1, total_wall)
print(f"OVERALL (15 seeds): wall={total_wall}ms")
print(f"  rejected attempts: {total_rejected}ms ({pct_rej_all:.0f}% of wall)")
print(f"  early-checkable reasons: {int(total_late)}ms ({pct_late_all:.0f}% of wall)")
print(f"  mean per seed: {total_wall // 15}ms wall  ({total_rejected // 15}ms wasted on rejections)")
