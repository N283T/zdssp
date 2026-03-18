#!/usr/bin/env python3
"""Check helix flags for specific residues."""
import json
import subprocess
import sys

input_file = sys.argv[1] if len(sys.argv) > 1 else "benchmarks/inputs/6j4w.json"
start = int(sys.argv[2]) if len(sys.argv) > 2 else 118
end = int(sys.argv[3]) if len(sys.argv) > 3 else 130

# Run zig with DSSP format (legacy) to see helix flags
result = subprocess.run(
    ["./zig-out/bin/dssp_zig", input_file],
    capture_output=True, text=True
)

lines = result.stdout.strip().split("\n")

# Find the residue lines (they start with residue number after header)
in_residues = False
for line in lines:
    if line.startswith("  #"):
        in_residues = True
        print(line)
        continue
    if in_residues and len(line) > 0:
        # Parse residue number from columns 1-5
        try:
            res_num = int(line[0:5].strip())
            if start <= res_num <= end:
                print(line)
        except:
            pass
