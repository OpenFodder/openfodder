import json
from collections import defaultdict

m = json.load(open('D:/Projects/openfodder/Tools/Analysis/baseline/runs/beach_44444.json', encoding='utf-8-sig'))

def find(o, k, results=None):
    if results is None: results = []
    if isinstance(o, dict):
        for kk, vv in o.items():
            if kk == k and isinstance(vv, list): results.append(vv)
            find(vv, k, results)
    elif isinstance(o, list):
        for i in o: find(i, k, results)
    return results

ts = find(m, 'timings')[0]
d = defaultdict(int)
c = defaultdict(int)
for e in ts:
    d[e['label']] += int(e['ms'])
    c[e['label']] += 1

print('Validate-prefixed labels:')
for lbl in sorted(d):
    if lbl.startswith('Validate'):
        print(f'  {lbl:<45}  count={c[lbl]}  total={d[lbl]} ms')
print()
print('Render & smoothing labels:')
for lbl in ['Render', 'Render.Smoothing', 'Smoothing.Jungle.GrammarBeachBankFinal',
            'Smoothing.Jungle.Transitions', 'Smoothing.Jungle.BuildCharMap',
            'Smoothing.Jungle.SmoothCharMap', 'Validate', 'Validate.Metrics',
            'Live.FlushStructureTerrain', 'Decor', 'Layout', 'Terrain',
            'PostPlacementCover']:
    print(f'  {lbl:<45}  count={c[lbl]}  total={d[lbl]} ms')

print()
print('attempts:')
for a in (m.get('retry') or {}).get('attempts', []):
    print(f"  attempt {a['attempt']} ok={a['ok']} elapsed={a['elapsedMs']}")
