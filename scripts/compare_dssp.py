#!/usr/bin/env python3
"""Compare zdssp output with reference C++ DSSP output.

Usage:
    python3 scripts/compare_dssp.py reference.dssp test.dssp
"""

import re
import sys


def parse_dssp_residues(filepath: str) -> list[dict]:
    """Parse per-residue lines from DSSP legacy output.

    Returns list of dicts with: num, chain, aa, ss, acc, phi, psi, tco, kappa, alpha
    """
    residues = []
    in_residues = False

    with open(filepath) as f:
        for line in f:
            # Detect start of residue section
            if line.strip().startswith("#  RESIDUE"):
                in_residues = True
                continue

            if not in_residues:
                continue

            if len(line) < 30:
                continue

            # Parse the residue line
            # C++ DSSP format (fixed columns):
            #   cols 0-4:   residue number (right-justified)
            #   col 5-9:    PDB seq_id (right-justified)
            #   col 10:     insertion code
            #   col 11:     chain
            #   col 13:     amino acid (1-letter)
            #   col 16:     secondary structure
            #   cols 35-37: ACC (right-justified)
            #   ...angles at fixed positions
            try:
                # Try to handle both C++ and Zig output formats
                # The Zig format uses + prefix for positive numbers
                parts = line.rstrip()
                if len(parts) < 40:
                    continue

                res = {}
                res["raw"] = parts

                # For Zig output, parse differently
                # The Zig format: "    1   +1 A T  ..."
                # The C++ format: "    1    1 A T  ..."

                residues.append(res)
            except (ValueError, IndexError):
                continue

    return residues


def extract_ss_string(filepath: str) -> str:
    """Extract secondary structure string from DSSP output."""
    ss = []
    in_residues = False

    with open(filepath) as f:
        for line in f:
            if line.strip().startswith("#  RESIDUE"):
                in_residues = True
                continue
            if not in_residues:
                continue
            if len(line) < 20:
                continue

            # C++ DSSP: column 16 is SS
            if len(line) > 16:
                ss_char = line[16]
                if ss_char == " ":
                    ss_char = "."
                ss.append(ss_char)

    return "".join(ss)


def extract_acc_values(filepath: str) -> list[int]:
    """Extract accessibility values from DSSP output."""
    accs = []
    in_residues = False

    with open(filepath) as f:
        for line in f:
            if line.strip().startswith("#  RESIDUE"):
                in_residues = True
                continue
            if not in_residues:
                continue
            if len(line) < 38:
                continue

            # C++ DSSP: columns 35-38 is ACC
            try:
                acc_str = line[35:38].strip()
                accs.append(int(acc_str))
            except (ValueError, IndexError):
                accs.append(-1)

    return accs


def extract_angles(filepath: str) -> list[dict]:
    """Extract phi, psi, tco, kappa, alpha angles from DSSP output."""
    angles = []
    in_residues = False

    with open(filepath) as f:
        for line in f:
            if line.strip().startswith("#  RESIDUE"):
                in_residues = True
                continue
            if not in_residues:
                continue
            if len(line) < 120:
                continue

            try:
                # C++ DSSP fixed columns for angles:
                # TCO:   91-97
                # KAPPA: 98-106
                # ALPHA: 107-115
                # PHI:   116-122
                # PSI:   123-129
                tco = float(line[91:97].strip())
                kappa = float(line[98:106].strip())
                alpha = float(line[107:115].strip())
                phi = float(line[116:122].strip())
                psi = float(line[123:129].strip())
                angles.append(
                    {
                        "tco": tco,
                        "kappa": kappa,
                        "alpha": alpha,
                        "phi": phi,
                        "psi": psi,
                    }
                )
            except (ValueError, IndexError):
                angles.append(None)

    return angles


def extract_zig_ss_string(filepath: str) -> str:
    """Extract SS string from Zig DSSP output (different column layout)."""
    ss = []
    in_residues = False

    with open(filepath) as f:
        for line in f:
            if line.strip().startswith("#  RESIDUE"):
                in_residues = True
                continue
            if not in_residues:
                continue
            line = line.rstrip()
            if len(line) < 20:
                continue

            # Zig output format - find SS column
            # The format is: "    1   +1 A T  E..."
            # Find the structure field after AA
            # Split by whitespace and find structure type
            parts = line.split()
            if len(parts) < 5:
                continue

            # In Zig format:
            # parts[0] = residue num
            # parts[1] = seq_id
            # parts[2] = chain
            # parts[3] = AA
            # parts[4] = structure info (like "E", "H", "T", "S", "B", etc.)
            # or empty if loop

            # Look for the SS character which is typically the 5th token
            # or can be found between AA and "S" markers
            # For the Zig output, we need to parse more carefully
            # Let's use position-based parsing for the Zig format too
            # The Zig format has: "    1   +1 A T  E     -A   34   0A ..."
            # Column ~14-15 seems to be the SS character

            # Actually, let's look at the structure after 'AA STRUCTURE' column
            # Find position after "A T" pattern
            idx = 0
            # Skip leading spaces and first number
            while idx < len(line) and (line[idx].isspace() or line[idx].isdigit()):
                idx += 1
            # Now at seq_id (might have + prefix)
            while idx < len(line) and not line[idx].isspace():
                idx += 1
            # Skip space
            while idx < len(line) and line[idx].isspace():
                idx += 1
            # Now at chain
            while idx < len(line) and not line[idx].isspace():
                idx += 1
            # Skip space
            while idx < len(line) and line[idx].isspace():
                idx += 1
            # Now at AA (single char)
            idx += 1
            # Skip spaces
            while idx < len(line) and line[idx].isspace():
                idx += 1
            # Now at structure type
            if idx < len(line):
                ss_char = line[idx]
                if ss_char.isspace() or ss_char.isdigit() or ss_char == "+":
                    ss_char = "."
                ss.append(ss_char)
            else:
                ss.append(".")

    return "".join(ss)


def extract_zig_acc_values(filepath: str) -> list[int]:
    """Extract accessibility values from Zig DSSP output."""
    accs = []
    in_residues = False

    with open(filepath) as f:
        for line in f:
            if line.strip().startswith("#  RESIDUE"):
                in_residues = True
                continue
            if not in_residues:
                continue
            line = line.rstrip()
            if len(line) < 20:
                continue

            # In Zig output, ACC is after BP2 column
            # Look for +NNN or NNN pattern after the structure/bridge columns
            # Actually, let's find it by counting fields
            parts = line.split()
            if len(parts) < 7:
                continue

            # Find ACC: it's the value with + prefix after bridge partner info
            # In Zig format: "    1   +1 A T           0   0 +244 ..."
            # parts: ['1', '+1', 'A', 'T', '0', '0', '+244', ...]
            # or with structure: ['1', '+1', 'A', 'T', 'E', '-A', '33', '0C', '+79', ...]

            # Search for the ACC value (prefixed with + or plain number after BP2)
            for j, p in enumerate(parts):
                if p.startswith("+") and len(p) > 1 and p[1:].isdigit():
                    try:
                        accs.append(int(p[1:]))
                        break
                    except ValueError:
                        pass
            else:
                accs.append(-1)

    return accs


def main():
    if len(sys.argv) < 3:
        print(f"Usage: {sys.argv[0]} reference.dssp test.dssp", file=sys.stderr)
        sys.exit(1)

    ref_file = sys.argv[1]
    test_file = sys.argv[2]

    print(f"Reference: {ref_file}")
    print(f"Test:      {test_file}")
    print()

    # Extract SS strings
    ref_ss = extract_ss_string(ref_file)
    test_ss = extract_zig_ss_string(test_file)

    print(f"=== Secondary Structure Comparison ===")
    print(f"Reference ({len(ref_ss)} residues): {ref_ss}")
    print(f"Test      ({len(test_ss)} residues): {test_ss}")

    if len(ref_ss) != len(test_ss):
        print(
            f"\nWARNING: Different number of residues! ref={len(ref_ss)} test={len(test_ss)}"
        )

    min_len = min(len(ref_ss), len(test_ss))
    matches = sum(1 for i in range(min_len) if ref_ss[i] == test_ss[i])
    mismatches = []
    for i in range(min_len):
        if ref_ss[i] != test_ss[i]:
            mismatches.append((i + 1, ref_ss[i], test_ss[i]))

    print(f"\nMatch: {matches}/{min_len} ({100.0 * matches / max(min_len, 1):.1f}%)")

    if mismatches:
        print(f"\nMismatches ({len(mismatches)}):")
        for pos, ref_c, test_c in mismatches:
            print(f"  Residue {pos}: ref='{ref_c}' test='{test_c}'")

    # Extract ACC values
    ref_acc = extract_acc_values(ref_file)
    test_acc = extract_zig_acc_values(test_file)

    if ref_acc and test_acc:
        print(f"\n=== Accessibility Comparison ===")
        min_acc_len = min(len(ref_acc), len(test_acc))
        acc_diffs = []
        for i in range(min_acc_len):
            if ref_acc[i] >= 0 and test_acc[i] >= 0:
                diff = abs(ref_acc[i] - test_acc[i])
                if diff > 0:
                    acc_diffs.append((i + 1, ref_acc[i], test_acc[i], diff))

        if acc_diffs:
            max_diff = max(d[3] for d in acc_diffs)
            avg_diff = sum(d[3] for d in acc_diffs) / len(acc_diffs)
            print(f"ACC differences: {len(acc_diffs)}/{min_acc_len} residues differ")
            print(f"Max difference: {max_diff} A^2")
            print(f"Avg difference: {avg_diff:.1f} A^2")
            if max_diff > 10:
                print(f"\nLarge differences (>10 A^2):")
                for pos, ref_v, test_v, diff in acc_diffs:
                    if diff > 10:
                        print(f"  Residue {pos}: ref={ref_v} test={test_v} diff={diff}")
        else:
            print(f"All {min_acc_len} ACC values match exactly!")


if __name__ == "__main__":
    main()
