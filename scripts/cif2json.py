#!/usr/bin/env python3
"""Convert mmCIF files to JSON format for zdssp.

Usage:
    python3 scripts/cif2json.py input.cif > output.json
    python3 scripts/cif2json.py input.cif output.json
"""

import json
import re
import sys
from collections import defaultdict
from pathlib import Path


# Standard amino acid 3-letter codes
STANDARD_AA = {
    "ALA",
    "ARG",
    "ASN",
    "ASP",
    "CYS",
    "GLN",
    "GLU",
    "GLY",
    "HIS",
    "ILE",
    "LEU",
    "LYS",
    "MET",
    "PHE",
    "PRO",
    "SER",
    "THR",
    "TRP",
    "TYR",
    "VAL",
}

# Backbone atom names
BACKBONE_ATOMS = {"N", "CA", "C", "O"}


def parse_mmcif_loop(lines: list[str], start: int) -> tuple[list[str], list[dict], int]:
    """Parse a loop_ block from mmCIF format.

    Returns (column_names, rows_as_dicts, next_line_index).
    """
    i = start
    columns = []

    # Read column names (lines starting with _)
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("_"):
            columns.append(line)
            i += 1
        else:
            break

    rows = []
    while i < len(lines):
        line = lines[i].strip()
        if (
            not line
            or line.startswith("_")
            or line.startswith("loop_")
            or line.startswith("#")
        ):
            break

        # Parse the data line - handle quoted strings
        tokens = tokenize_cif_line(line)

        # Some rows may span multiple lines
        while len(tokens) < len(columns) and i + 1 < len(lines):
            i += 1
            next_line = lines[i].strip()
            if (
                not next_line
                or next_line.startswith("_")
                or next_line.startswith("loop_")
                or next_line.startswith("#")
            ):
                break
            tokens.extend(tokenize_cif_line(next_line))

        if len(tokens) >= len(columns):
            row = {}
            for col_idx, col_name in enumerate(columns):
                row[col_name] = tokens[col_idx]
            rows.append(row)

        i += 1

    return columns, rows, i


def tokenize_cif_line(line: str) -> list[str]:
    """Tokenize a CIF data line, handling single-quoted strings."""
    tokens = []
    i = 0
    while i < len(line):
        if line[i].isspace():
            i += 1
            continue

        if line[i] == "'":
            # Single-quoted string
            end = line.find("'", i + 1)
            while end != -1 and end + 1 < len(line) and not line[end + 1].isspace():
                end = line.find("'", end + 1)
            if end == -1:
                end = len(line) - 1
            tokens.append(line[i + 1 : end])
            i = end + 1
        elif line[i] == '"':
            # Double-quoted string
            end = line.find('"', i + 1)
            if end == -1:
                end = len(line) - 1
            tokens.append(line[i + 1 : end])
            i = end + 1
        else:
            # Unquoted token
            end = i
            while end < len(line) and not line[end].isspace():
                end += 1
            tokens.append(line[i:end])
            i = end

    return tokens


def parse_mmcif(filepath: str) -> dict:
    """Parse an mmCIF file and extract atom_site and struct_conn data."""
    with open(filepath) as f:
        lines = f.readlines()

    atom_site_rows = []
    struct_conn_rows = []
    atom_site_cols = []
    struct_conn_cols = []

    i = 0
    while i < len(lines):
        line = lines[i].strip()

        if line == "loop_":
            # Peek at next line to see which category
            if i + 1 < len(lines):
                next_line = lines[i + 1].strip()
                if next_line.startswith("_atom_site."):
                    atom_site_cols, atom_site_rows, i = parse_mmcif_loop(lines, i + 1)
                    continue
                elif next_line.startswith("_struct_conn."):
                    struct_conn_cols, struct_conn_rows, i = parse_mmcif_loop(
                        lines, i + 1
                    )
                    continue

        i += 1

    return {
        "atom_site": atom_site_rows,
        "struct_conn": struct_conn_rows,
    }


def build_residue_json(atom_site_rows: list[dict]) -> list[dict]:
    """Group atom_site rows by residue and build JSON residue list."""
    # Group atoms by (chain_id, seq_id, comp_id)
    # Use auth_ fields for compatibility with DSSP
    residues_map: dict[tuple, dict] = {}
    residue_order: list[tuple] = []

    for row in atom_site_rows:
        group = row.get("_atom_site.group_PDB", "ATOM")
        if group not in ("ATOM", "HETATM"):
            continue

        # Only take model 1
        model_num = row.get("_atom_site.pdbx_PDB_model_num", "1")
        if model_num != "1":
            continue

        # Skip alternate conformations (take first one only)
        alt_id = row.get("_atom_site.label_alt_id", ".")
        if alt_id not in (".", "A", "?"):
            continue

        comp_id = row.get(
            "_atom_site.auth_comp_id", row.get("_atom_site.label_comp_id", "")
        )

        # Only standard amino acids
        if comp_id not in STANDARD_AA:
            continue

        chain_id = row.get(
            "_atom_site.auth_asym_id", row.get("_atom_site.label_asym_id", "")
        )
        seq_id_str = row.get(
            "_atom_site.auth_seq_id", row.get("_atom_site.label_seq_id", "0")
        )

        try:
            seq_id = int(seq_id_str)
        except ValueError:
            continue

        atom_name = row.get(
            "_atom_site.auth_atom_id", row.get("_atom_site.label_atom_id", "")
        )

        try:
            x = float(row.get("_atom_site.Cartn_x", "0"))
            y = float(row.get("_atom_site.Cartn_y", "0"))
            z = float(row.get("_atom_site.Cartn_z", "0"))
        except ValueError:
            continue

        key = (chain_id, seq_id, comp_id)

        if key not in residues_map:
            residues_map[key] = {
                "chain_id": chain_id,
                "seq_id": seq_id,
                "compound_id": comp_id,
                "backbone": {},
                "side_chain": [],
            }
            residue_order.append(key)

        res = residues_map[key]

        if atom_name in BACKBONE_ATOMS:
            res["backbone"][atom_name] = [x, y, z]
        else:
            res["side_chain"].append(
                {
                    "name": atom_name,
                    "pos": [x, y, z],
                }
            )

    # Build output list
    result = []
    for key in residue_order:
        res = residues_map[key]
        entry: dict = {
            "chain_id": res["chain_id"],
            "seq_id": res["seq_id"],
            "compound_id": res["compound_id"],
            "atoms": {},
        }

        for atom_name in ("N", "CA", "C", "O"):
            if atom_name in res["backbone"]:
                entry["atoms"][atom_name] = res["backbone"][atom_name]

        if res["side_chain"]:
            entry["side_chain"] = res["side_chain"]

        result.append(entry)

    return result


def build_ss_bonds(struct_conn_rows: list[dict]) -> list[dict]:
    """Extract disulfide bonds from struct_conn records."""
    ss_bonds = []

    for row in struct_conn_rows:
        conn_type = row.get("_struct_conn.conn_type_id", "")
        if conn_type != "disulf":
            continue

        chain1 = row.get(
            "_struct_conn.ptnr1_auth_asym_id",
            row.get("_struct_conn.ptnr1_label_asym_id", ""),
        )
        chain2 = row.get(
            "_struct_conn.ptnr2_auth_asym_id",
            row.get("_struct_conn.ptnr2_label_asym_id", ""),
        )

        seq1_str = row.get(
            "_struct_conn.ptnr1_auth_seq_id",
            row.get("_struct_conn.ptnr1_label_seq_id", "0"),
        )
        seq2_str = row.get(
            "_struct_conn.ptnr2_auth_seq_id",
            row.get("_struct_conn.ptnr2_label_seq_id", "0"),
        )

        try:
            seq1 = int(seq1_str)
            seq2 = int(seq2_str)
        except ValueError:
            continue

        ss_bonds.append(
            {
                "chain1": chain1,
                "seq1": seq1,
                "chain2": chain2,
                "seq2": seq2,
            }
        )

    return ss_bonds


def convert(filepath: str) -> dict:
    """Convert an mmCIF file to zdssp JSON format."""
    data = parse_mmcif(filepath)

    residues = build_residue_json(data["atom_site"])
    ss_bonds = build_ss_bonds(data["struct_conn"])

    result: dict = {"residues": residues}
    if ss_bonds:
        result["ss_bonds"] = ss_bonds

    return result


def main():
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} input.cif [output.json]", file=sys.stderr)
        sys.exit(1)

    input_path = sys.argv[1]
    result = convert(input_path)

    output = json.dumps(result, indent=2)

    if len(sys.argv) >= 3:
        output_path = sys.argv[2]
        with open(output_path, "w") as f:
            f.write(output)
            f.write("\n")
        print(
            f"Wrote {output_path} ({len(result['residues'])} residues)", file=sys.stderr
        )
    else:
        print(output)


if __name__ == "__main__":
    main()
