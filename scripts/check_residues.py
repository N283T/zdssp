#!/usr/bin/env python3
"""Check residue data around a specific index."""
import json
import sys

data = json.load(sys.stdin)
residues = data.get("residues", [])

start = int(sys.argv[1]) if len(sys.argv) > 1 else 120
end = int(sys.argv[2]) if len(sys.argv) > 2 else 132
source = sys.argv[3] if len(sys.argv) > 3 else "output"

print(f"{source} around indices {start}-{end}:")
for i in range(start, end):
    if i < len(residues):
        res = residues[i]
        hb = res.get("hbonds", {})
        a0 = hb.get("acceptor_0", {})
        ss = res.get("secondary_structure", " ")
        print(f"  idx {i}, seq {res.get('seq_id')} ({res.get('compound_id')}): ss={repr(ss)}, acceptor_0: res={a0.get('residue')}, energy={a0.get('energy')}")
