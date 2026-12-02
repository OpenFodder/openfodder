#!/usr/bin/env python3
"""Dump a tile window around a coordinate, showing tile IDs and class."""
import os, sys, struct
sys.path.insert(0, os.path.dirname(__file__))
from audit import load_map, classify, W, H

def short(t):
    return f'{t:>4}'

def dump(seed, cx, cy, half=4):
    path = f'D:/Projects/openfodder/Run/audit_j_{seed}.map'
    g = load_map(path)
    print(f'seed={seed} center=({cx},{cy})  W={W} H={H}')
    print('     ', end='')
    for x in range(max(0,cx-half), min(W,cx+half+1)):
        print(f' {x:>4}', end='')
    print()
    for y in range(max(0,cy-half), min(H,cy+half+1)):
        print(f'y={y:>3}', end='')
        for x in range(max(0,cx-half), min(W,cx+half+1)):
            print(' ' + short(g[y][x]), end='')
        print()
    print()
    # also classes
    print('     ', end='')
    for x in range(max(0,cx-half), min(W,cx+half+1)):
        print(f' {x:>4}', end='')
    print()
    for y in range(max(0,cy-half), min(H,cy+half+1)):
        print(f'y={y:>3}', end='')
        for x in range(max(0,cx-half), min(W,cx+half+1)):
            cls = classify(g[y][x])[:4]
            print(f' {cls:>4}', end='')
        print()

if __name__ == '__main__':
    seed = int(sys.argv[1])
    cx = int(sys.argv[2])
    cy = int(sys.argv[3])
    half = int(sys.argv[4]) if len(sys.argv) > 4 else 4
    dump(seed, cx, cy, half)
