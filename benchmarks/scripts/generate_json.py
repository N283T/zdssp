#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["gemmi>=0.6.0"]
# ///
"""Generate benchmark JSON files from PDB/mmCIF structures.

Converts protein structures to the minimal JSON format required by dssp-zig,
excluding file I/O overhead from benchmark measurements.

Usage:
    ./generate_json.py 1crn.cif -o inputs/1crn.json.gz
    ./generate_json.py structures/*.cif -o inputs/
    ./generate_json.py structures/*.cif -o inputs/ -j 8  # parallel
    ./generate_json.py /mmCIF/ -o inputs/ -j 0 --format cif  # use CifWalk
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor, as_completed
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


def process_file_wrapper(
    args: tuple[Path, Path, bool],
) -> dict[str, Any] | tuple[Path, str]:
    """Wrapper for process_file for use with ProcessPoolExecutor.

    Args:
        args: Tuple of (input_path, output_path, compress)

    Returns:
        Statistics dictionary on success, or (input_path, error_msg) on failure
    """
    input_path, output_path, compress = args
    try:
        return process_file(input_path, output_path, compress=compress)
    except Exception as e:
        return (input_path, str(e))


def collect_input_files(paths: list[Path], fmt: str | None = None) -> list[Path]:
    """Collect input files from paths, expanding directories.

    Args:
        paths: List of file or directory paths
        fmt: File format filter ("cif", "pdb", or None for auto)

    Returns:
        List of input files
    """
    files: list[Path] = []

    for path in paths:
        if path.is_dir():
            if fmt == "cif":
                # Use gemmi.CifWalk for faster CIF directory traversal
                for cif_path in gemmi.CifWalk(str(path)):
                    files.append(Path(cif_path))
            elif fmt == "pdb":
                # Find PDB files
                files.extend(path.rglob("*.pdb"))
                files.extend(path.rglob("*.pdb.gz"))
                files.extend(path.rglob("*.ent"))
                files.extend(path.rglob("*.ent.gz"))
            else:
                # Auto: find all supported formats
                files.extend(path.rglob("*.cif"))
                files.extend(path.rglob("*.cif.gz"))
                files.extend(path.rglob("*.pdb"))
                files.extend(path.rglob("*.pdb.gz"))
                files.extend(path.rglob("*.ent"))
                files.extend(path.rglob("*.ent.gz"))
        elif path.exists():
            files.append(path)
        else:
            print(f"Warning: {path} does not exist, skipping", file=sys.stderr)

    return sorted(set(files))  # Remove duplicates and sort


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate benchmark JSON from PDB/mmCIF files"
    )
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="Input PDB/mmCIF files or directories",
    )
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
    parser.add_argument(
        "-f",
        "--format",
        choices=["cif", "pdb", "auto"],
        default="auto",
        help="Input format: cif (uses fast CifWalk), pdb, or auto (default: auto)",
    )
    parser.add_argument("-v", "--verbose", action="store_true", help="Verbose output")
    parser.add_argument(
        "-j",
        "--jobs",
        type=int,
        default=1,
        help="Number of parallel jobs (default: 1, use 0 for all CPUs)",
    )

    args = parser.parse_args()

    # Determine number of workers
    n_jobs = args.jobs
    if n_jobs == 0:
        n_jobs = os.cpu_count() or 1
    elif n_jobs < 0:
        n_jobs = max(1, (os.cpu_count() or 1) + n_jobs)

    # Collect all input files (expand directories)
    fmt = args.format if args.format != "auto" else None
    input_files = collect_input_files(args.inputs, fmt)

    if not input_files:
        print("No valid input files found", file=sys.stderr)
        return 1

    print(f"Found {len(input_files)} input files")

    # Determine if output is directory or file
    output_is_dir = args.output.is_dir() or len(input_files) > 1

    if output_is_dir:
        args.output.mkdir(parents=True, exist_ok=True)

    # Build list of tasks
    tasks: list[tuple[Path, Path, bool]] = []
    for input_path in input_files:
        # Handle .gz extension for stem
        stem = input_path.stem
        if stem.endswith((".cif", ".pdb", ".ent")):
            stem = Path(stem).stem

        if output_is_dir:
            out_name = stem + ".json"
            output_path = args.output / out_name
        else:
            output_path = args.output

        tasks.append((input_path, output_path, not args.no_compress))

    stats_list: list[dict[str, Any]] = []
    errors: list[tuple[Path, str]] = []

    # Process files
    if n_jobs == 1:
        # Sequential processing
        for i, task in enumerate(tasks, 1):
            result = process_file_wrapper(task)
            if isinstance(result, dict):
                stats_list.append(result)
                if args.verbose:
                    print(
                        f"[{i}/{len(tasks)}] {result['name']}: "
                        f"{result['residues']} residues"
                    )
            else:
                errors.append(result)
                print(f"Error processing {result[0]}: {result[1]}", file=sys.stderr)
    else:
        # Parallel processing
        print(f"Processing {len(tasks)} files with {n_jobs} workers...")
        with ProcessPoolExecutor(max_workers=n_jobs) as executor:
            futures = {
                executor.submit(process_file_wrapper, task): task for task in tasks
            }
            completed = 0
            for future in as_completed(futures):
                completed += 1
                result = future.result()
                if isinstance(result, dict):
                    stats_list.append(result)
                    if args.verbose:
                        print(
                            f"[{completed}/{len(tasks)}] {result['name']}: "
                            f"{result['residues']} residues"
                        )
                    elif completed % 100 == 0 or completed == len(tasks):
                        print(
                            f"Progress: {completed}/{len(tasks)} files processed",
                            end="\r",
                        )
                else:
                    errors.append(result)
                    print(f"Error processing {result[0]}: {result[1]}", file=sys.stderr)

        print()  # Clear progress line

    # Report errors
    if errors:
        print(f"\n{len(errors)} files failed to process", file=sys.stderr)

    # Summary
    if stats_list:
        total_residues = sum(s["residues"] for s in stats_list)
        total_size = sum(s["size_bytes"] for s in stats_list)
        print(
            f"\nProcessed {len(stats_list)} files: "
            f"{total_residues} total residues, "
            f"{total_size:,} bytes"
        )

    return 0 if not errors else 1


if __name__ == "__main__":
    sys.exit(main())
