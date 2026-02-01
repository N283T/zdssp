#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["gemmi>=0.6.0", "rich>=13.0", "typer>=0.9"]
# ///
"""Generate benchmark JSON files from mmCIF structures.

Converts protein structures to the minimal JSON format required by dssp-zig,
excluding file I/O overhead from benchmark measurements.

Usage:
    # Process single file
    ./generate_json.py structure.cif output.json.gz

    # Process directory (recursive, parallel with CifWalk)
    ./generate_json.py /mmCIF/ outputs/ --workers 8
"""

from __future__ import annotations

import gzip
import json
import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from typing import Annotated, Any

import gemmi
import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    SpinnerColumn,
    TextColumn,
    TimeElapsedColumn,
)
from rich.table import Table

console = Console()
app = typer.Typer(help=__doc__)


def structure_to_dict(structure: gemmi.Structure) -> dict[str, Any]:
    """Convert gemmi Structure to dssp-zig JSON format.

    Uses gemmi's built-in methods for efficient filtering.

    Args:
        structure: Parsed gemmi Structure

    Returns:
        Dictionary in dssp-zig JSON format
    """
    # Save connections before modifying structure
    connections = list(structure.connections)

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
        return {"residue_count": 0, "residues": residues}

    # Build mapping from (chain_name, seqid_str) -> label_seq for SS bond conversion
    # seqid_str includes insertion code (e.g., "40" or "40A")
    seqid_to_label: dict[tuple[str, str], int] = {}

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
            # Only map complete residues - SS bonds referencing incomplete
            # residues will be excluded (label lookup will return None)
            if res_dict is not None:
                residues.append(res_dict)
                seqid_str = str(residue.seqid)
                seqid_to_label[(chain.name, seqid_str)] = residue.label_seq

    # Extract disulfide bonds and convert to label_seq
    # Bonds to incomplete or non-polymer residues are excluded
    ss_bonds: list[dict[str, Any]] = []
    for conn in connections:
        if conn.type == gemmi.ConnectionType.Disulf:
            chain1 = conn.partner1.chain_name
            chain2 = conn.partner2.chain_name
            seqid1 = str(conn.partner1.res_id.seqid)
            seqid2 = str(conn.partner2.res_id.seqid)

            # Convert auth_seq_id to label_seq
            label1 = seqid_to_label.get((chain1, seqid1))
            label2 = seqid_to_label.get((chain2, seqid2))

            if label1 is not None and label2 is not None:
                ss_bonds.append(
                    {
                        "chain1": chain1,
                        "seq1": label1,
                        "chain2": chain2,
                        "seq2": label2,
                    }
                )

    result: dict[str, Any] = {"residue_count": len(residues), "residues": residues}
    if ss_bonds:
        result["ss_bonds"] = ss_bonds

    return result


def residue_to_dict(residue: gemmi.Residue, chain_id: str) -> dict[str, Any] | None:
    """Convert a single residue to dictionary format.

    Args:
        residue: gemmi Residue object
        chain_id: Chain identifier

    Returns:
        Dictionary with residue data, or None if missing backbone atoms or UNK residue
    """
    # Skip UNK (unknown) residues - they have different H-bond energy calculations
    # between dssp-zig and mkdssp, causing comparison differences (e.g., 6oig)
    if residue.name == "UNK":
        return None

    # Get backbone atoms using find_atom (handles altloc automatically)
    atoms: dict[str, list[float]] = {}
    backbone_names = ["N", "CA", "C", "O"]

    for name in backbone_names:
        atom = residue.find_atom(name, "*")
        if atom is not None:
            atoms[name] = [atom.pos.x, atom.pos.y, atom.pos.z]

    # Skip incomplete residues (missing any backbone atom)
    # This matches mkdssp behavior which filters with std::erase_if(!mComplete)
    if len(atoms) != 4:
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
        "seq_id": residue.label_seq,  # Use label_seq_id (unique, matches mkdssp)
        "compound_id": residue.name,
        "atoms": atoms,
    }

    if side_chain:
        result["side_chain"] = side_chain

    return result


def process_file(
    input_path: Path, output_path: Path, *, compress: bool = True
) -> dict[str, Any] | None:
    """Process a single structure file.

    Args:
        input_path: Path to PDB or mmCIF file
        output_path: Path for output JSON file
        compress: Whether to gzip compress the output

    Returns:
        Statistics dictionary, or None if no residues (file not written)
    """
    # Read structure
    structure = gemmi.read_structure(str(input_path))

    # Convert to dict
    data = structure_to_dict(structure)

    # Skip structures with no residues
    n_residues = len(data["residues"])
    if n_residues == 0:
        return None

    # Write output
    json_str = json.dumps(data, separators=(",", ":"))

    output_path.parent.mkdir(parents=True, exist_ok=True)

    if compress:
        if not output_path.suffix == ".gz":
            output_path = output_path.with_suffix(output_path.suffix + ".gz")
        with gzip.open(output_path, "wt", encoding="utf-8") as f:
            f.write(json_str)
    else:
        with open(output_path, "w", encoding="utf-8") as f:
            f.write(json_str)

    # Collect statistics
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
) -> dict[str, Any] | None | tuple[Path, str]:
    """Wrapper for process_file for use with ProcessPoolExecutor.

    Args:
        args: Tuple of (input_path, output_path, compress)

    Returns:
        Statistics dictionary on success, None if skipped (no residues),
        or (input_path, error_msg) on failure
    """
    input_path, output_path, compress = args
    try:
        return process_file(input_path, output_path, compress=compress)
    except Exception as e:
        return (input_path, str(e))


def collect_input_files(paths: list[Path]) -> list[Path]:
    """Collect CIF files from paths, expanding directories with CifWalk.

    Args:
        paths: List of file or directory paths

    Returns:
        List of input files
    """
    files: list[Path] = []

    for path in paths:
        if path.is_dir():
            # Use gemmi.CifWalk for fast CIF directory traversal (handles .cif.gz too)
            for cif_path in gemmi.CifWalk(str(path)):
                files.append(Path(cif_path))
        elif path.exists():
            files.append(path)
        else:
            console.print(f"[yellow]Warning: {path} does not exist, skipping[/yellow]")

    return files


def get_base_stem(path: Path) -> str:
    """Get the base filename stem, handling .cif.gz compression."""
    stem = path.stem
    if stem.endswith(".cif"):
        stem = Path(stem).stem
    return stem


@app.command()
def generate(
    input_path: Annotated[
        Path,
        typer.Argument(help="Input CIF file or directory"),
    ],
    output_path: Annotated[
        Path,
        typer.Argument(help="Output file or directory"),
    ],
    workers: Annotated[
        int,
        typer.Option(
            "--workers",
            "-w",
            help="Number of parallel workers (0 = all CPUs)",
        ),
    ] = 0,
    no_compress: Annotated[
        bool,
        typer.Option("--no-compress", help="Don't gzip compress output"),
    ] = False,
    no_index: Annotated[
        bool,
        typer.Option("--no-index", help="Skip generating index.json"),
    ] = False,
) -> None:
    """Generate benchmark JSON from mmCIF files."""
    if not input_path.exists():
        console.print(f"[red]Error: Path not found: {input_path}[/red]")
        raise typer.Exit(1)

    # Single file mode
    if input_path.is_file():
        stem = get_base_stem(input_path)
        if output_path.is_dir():
            out_file = output_path.joinpath(f"{stem}.json")
        else:
            out_file = output_path

        try:
            stats = process_file(input_path, out_file, compress=not no_compress)
            if stats is None:
                console.print(
                    f"[yellow]Skipped {input_path.name}[/yellow] (no residues)"
                )
            else:
                console.print(
                    f"[green]Generated {out_file.name}[/green] "
                    f"({stats['residues']} residues, {stats['size_bytes']:,} bytes)"
                )
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            raise typer.Exit(1) from None
        return

    # Directory mode (uses CifWalk for fast traversal)
    console.print(f"[bold]Scanning {input_path}...[/bold]")
    input_files = collect_input_files([input_path])
    console.print(f"Found [cyan]{len(input_files):,}[/cyan] CIF files\n")

    if len(input_files) == 0:
        console.print("[yellow]No files found[/yellow]")
        return

    output_path.mkdir(parents=True, exist_ok=True)

    # Build list of tasks
    tasks: list[tuple[Path, Path, bool]] = []
    for file_path in input_files:
        stem = get_base_stem(file_path)
        out_file = output_path.joinpath(f"{stem}.json")
        tasks.append((file_path, out_file, not no_compress))

    # Determine worker count
    if workers <= 0:
        workers = max(1, mp.cpu_count() - 1)

    console.print(f"Processing with [cyan]{workers}[/cyan] workers...\n")

    # Process files
    stats_list: list[dict[str, Any]] = []
    errors: list[tuple[Path, str]] = []
    skipped = 0

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Processing", total=len(tasks))

        with ProcessPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(process_file_wrapper, t): t for t in tasks}

            for future in as_completed(futures):
                result = future.result()
                progress.advance(task)

                if result is None:
                    skipped += 1
                elif isinstance(result, dict):
                    stats_list.append(result)
                else:
                    errors.append(result)

    # Summary table
    console.print()
    table = Table(title="Summary")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right")

    table.add_row("Processed", f"{len(stats_list):,}")
    if skipped:
        table.add_row("Skipped (no residues)", f"[yellow]{skipped:,}[/yellow]")
    if errors:
        table.add_row("Errors", f"[red]{len(errors):,}[/red]")
    total_residues = sum(s["residues"] for s in stats_list)
    total_size = sum(s["size_bytes"] for s in stats_list)
    table.add_row("Total residues", f"{total_residues:,}")
    table.add_row("Total size", f"{total_size / 1024 / 1024:.1f} MB")

    console.print(table)

    if errors:
        console.print(f"\n[red]{len(errors)} files failed:[/red]")
        for path, error in errors[:5]:
            console.print(f"  - {path.name}: {error}")
        if len(errors) > 5:
            console.print(f"  ... and {len(errors) - 5} more")
        raise typer.Exit(1)

    # Generate index.json (default, skip with --no-index)
    if not no_index:
        from datetime import datetime, timezone

        index_path = output_path / "index.json"
        entries = dict(sorted((s["name"], s["residues"]) for s in stats_list))
        index_data = {
            "version": 1,
            "created": datetime.now(timezone.utc).isoformat(),
            "source": str(input_path),
            "total": len(entries),
            "entries": entries,
        }
        index_path.write_text(json.dumps(index_data, indent=2))
        console.print(f"\n[green]Index saved:[/green] {index_path}")

    console.print(f"\n[green]Done![/green] Output saved to: {output_path}")


if __name__ == "__main__":
    app()
