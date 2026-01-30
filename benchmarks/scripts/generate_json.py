#!/usr/bin/env python3
"""Generate benchmark JSON files from PDB/mmCIF structures.

Converts protein structures to the minimal JSON format required by dssp-zig,
excluding file I/O overhead from benchmark measurements.

Usage:
    python generate_json.py 1crn.cif -o inputs/1crn.json.gz
    python generate_json.py structures/*.cif -o inputs/
"""

from __future__ import annotations

import argparse
import gzip
import json
import sys
from pathlib import Path
from typing import Any

import gemmi


def structure_to_dict(structure: gemmi.Structure) -> dict[str, Any]:
    """Convert gemmi Structure to dssp-zig JSON format.

    Uses gemmi's built-in methods for efficient filtering.

    Args:
        structure: Parsed gemmi Structure

    Returns:
        Dictionary in dssp-zig JSON format
    """
    # Extract disulfide bonds BEFORE removing anything
    ss_bonds: list[dict[str, Any]] = []
    for conn in structure.connections:
        if conn.type == gemmi.ConnectionType.Disulf:
            ss_bonds.append(
                {
                    "chain1": conn.partner1.chain_name,
                    "seq1": conn.partner1.res_id.seqid.num,
                    "chain2": conn.partner2.chain_name,
                    "seq2": conn.partner2.res_id.seqid.num,
                }
            )

    # Setup entities to populate entity_type (needed for PDB files)
    structure.setup_entities()

    # Use gemmi's built-in methods for efficient filtering
    structure.remove_alternative_conformations()
    structure.remove_hydrogens()
    structure.remove_ligands_and_waters()
    structure.remove_empty_chains()

    residues: list[dict[str, Any]] = []

    # Process first model only
    if not structure:
        return {"residues": residues}

    model = structure[0]
    for chain in model:
        # Use get_polymer() to get only polymer residues
        polymer = chain.get_polymer()
        if not polymer:
            continue

        # Only process L-peptides (standard proteins)
        # Skip DNA, RNA, and other polymer types
        if polymer.check_polymer_type() != gemmi.PolymerType.PeptideL:
            continue

        for residue in polymer:
            res_dict = residue_to_dict(residue, chain.name)
            if res_dict is not None:
                residues.append(res_dict)

    result: dict[str, Any] = {"residues": residues}
    if ss_bonds:
        result["ss_bonds"] = ss_bonds

    return result


def residue_to_dict(residue: gemmi.Residue, chain_id: str) -> dict[str, Any] | None:
    """Convert a single residue to dictionary format.

    Args:
        residue: gemmi Residue object
        chain_id: Chain identifier

    Returns:
        Dictionary with residue data, or None if missing backbone atoms
    """
    # Get backbone atoms using find_atom (handles altloc automatically)
    atoms: dict[str, list[float]] = {}
    backbone_names = ["N", "CA", "C", "O"]

    for name in backbone_names:
        atom = residue.find_atom(name, "*")
        if atom is not None:
            atoms[name] = [atom.pos.x, atom.pos.y, atom.pos.z]

    # Skip residues without any backbone atoms
    if not atoms:
        return None

    # Get side chain atoms (H already removed by remove_hydrogens)
    side_chain: list[dict[str, Any]] = []
    backbone_set = set(backbone_names)

    for atom in residue:
        if atom.name not in backbone_set:
            side_chain.append(
                {"name": atom.name, "pos": [atom.pos.x, atom.pos.y, atom.pos.z]}
            )

    result: dict[str, Any] = {
        "chain_id": chain_id,
        "seq_id": residue.seqid.num,
        "compound_id": residue.name,
        "atoms": atoms,
    }

    if side_chain:
        result["side_chain"] = side_chain

    return result


def process_file(
    input_path: Path, output_path: Path, *, compress: bool = True
) -> dict[str, Any]:
    """Process a single structure file.

    Args:
        input_path: Path to PDB or mmCIF file
        output_path: Path for output JSON file
        compress: Whether to gzip compress the output

    Returns:
        Statistics dictionary
    """
    # Read structure
    structure = gemmi.read_structure(str(input_path))

    # Convert to dict
    data = structure_to_dict(structure)

    # Write output
    json_str = json.dumps(data, separators=(",", ":"))

    if compress:
        if not output_path.suffix == ".gz":
            output_path = output_path.with_suffix(output_path.suffix + ".gz")
        with gzip.open(output_path, "wt", encoding="utf-8") as f:
            f.write(json_str)
    else:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(json_str)

    # Collect statistics
    n_residues = len(data["residues"])
    n_ss_bonds = len(data.get("ss_bonds", []))
    complete_residues = sum(1 for r in data["residues"] if len(r.get("atoms", {})) == 4)
    file_size = output_path.stat().st_size

    return {
        "name": input_path.stem,
        "residues": n_residues,
        "complete": complete_residues,
        "ss_bonds": n_ss_bonds,
        "size_bytes": file_size,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate benchmark JSON from PDB/mmCIF files"
    )
    parser.add_argument("inputs", nargs="+", type=Path, help="Input PDB/mmCIF files")
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("inputs"),
        help="Output file or directory (default: inputs/)",
    )
    parser.add_argument(
        "--no-compress", action="store_true", help="Don't gzip compress output"
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")

    args = parser.parse_args()

    # Determine if output is directory or file
    output_is_dir = args.output.is_dir() or len(args.inputs) > 1

    if output_is_dir:
        args.output.mkdir(parents=True, exist_ok=True)

    stats_list = []

    for input_path in args.inputs:
        if not input_path.exists():
            print(f"Warning: {input_path} does not exist, skipping", file=sys.stderr)
            continue

        if output_is_dir:
            out_name = input_path.stem + ".json"
            output_path = args.output / out_name
        else:
            output_path = args.output

        try:
            stats = process_file(input_path, output_path, compress=not args.no_compress)
            stats_list.append(stats)

            if args.verbose:
                print(
                    f"{stats['name']}: {stats['residues']} residues, "
                    f"{stats['complete']} complete, "
                    f"{stats['ss_bonds']} SS-bonds, "
                    f"{stats['size_bytes']} bytes"
                )
        except Exception as e:
            print(f"Error processing {input_path}: {e}", file=sys.stderr)
            continue

    # Summary
    if stats_list:
        total_residues = sum(s["residues"] for s in stats_list)
        total_size = sum(s["size_bytes"] for s in stats_list)
        print(
            f"\nProcessed {len(stats_list)} files: "
            f"{total_residues} total residues, "
            f"{total_size:,} bytes"
        )

    return 0


if __name__ == "__main__":
    sys.exit(main())
