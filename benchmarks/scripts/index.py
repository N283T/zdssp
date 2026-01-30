#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["rich", "typer"]
# ///
"""Build an index of benchmark structures with residue counts.

Usage:
    ./index.py benchmarks/inputs/ -o benchmarks/inputs/index.json
    ./index.py benchmarks/inputs/ --analyze
"""

from __future__ import annotations

import gzip
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import (
    BarColumn,
    Progress,
    SpinnerColumn,
    TaskProgressColumn,
    TextColumn,
)
from rich.table import Table

app = typer.Typer(help="Build index of benchmark structures")
console = Console()


def count_residues(json_path: Path) -> int | None:
    """Count residues in a structure JSON file.

    Supports both plain .json and compressed .json.gz files.
    Uses residue_count field if available, otherwise counts residues array.
    """
    try:
        if json_path.suffix == ".gz":
            with gzip.open(json_path, "rt", encoding="utf-8") as f:
                data = json.load(f)
        else:
            data = json.loads(json_path.read_text())

        # Use residue_count field if available (faster for large files)
        if "residue_count" in data:
            return data["residue_count"]
        return len(data.get("residues", []))
    except (json.JSONDecodeError, OSError, gzip.BadGzipFile):
        return None


@app.command()
def main(
    input_dir: Annotated[
        Path,
        typer.Argument(help="Directory containing structure JSON files"),
    ],
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output index file path"),
    ] = None,
    analyze: Annotated[
        bool,
        typer.Option("--analyze", "-a", help="Show distribution analysis only"),
    ] = False,
) -> None:
    """Build residue count index from structure files."""
    if not input_dir.is_dir():
        console.print(f"[red]Error:[/red] Not a directory: {input_dir}")
        raise typer.Exit(1)

    # Find all JSON files (both plain and gzipped)
    json_files = list(input_dir.glob("*.json")) + list(input_dir.glob("*.json.gz"))

    # Exclude index.json if it exists
    json_files = [f for f in json_files if f.name != "index.json"]

    if not json_files:
        console.print(f"[red]Error:[/red] No JSON files found in {input_dir}")
        raise typer.Exit(1)

    console.print(f"Found [cyan]{len(json_files):,}[/cyan] structure files")

    # Build index
    entries: dict[str, int] = {}
    errors: list[str] = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TaskProgressColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Indexing...", total=len(json_files))

        for json_file in json_files:
            pdb_id = json_file.stem
            n_residues = count_residues(json_file)

            if n_residues is not None:
                entries[pdb_id] = n_residues
            else:
                errors.append(pdb_id)

            progress.advance(task)

    console.print(f"Indexed [cyan]{len(entries):,}[/cyan] structures")
    if errors:
        console.print(f"[yellow]Errors:[/yellow] {len(errors)} files failed to parse")

    # Analyze distribution
    if analyze or output is None:
        show_distribution(entries)
        if output is None and not analyze:
            console.print("\n[dim]Use --output to save index to file[/dim]")
        return

    # Save index
    output.parent.mkdir(parents=True, exist_ok=True)

    index_data = {
        "version": 1,
        "created": datetime.now(timezone.utc).isoformat(),
        "source": str(input_dir),
        "total": len(entries),
        "entries": entries,
    }

    output.write_text(json.dumps(index_data, indent=2))
    console.print(f"\n[green]Saved:[/green] {output}")


def show_distribution(entries: dict[str, int]) -> None:
    """Display residue count distribution."""
    # Bins for residue counts (logarithmic scale)
    bins = [
        ("0-100", 0, 100),
        ("100-500", 100, 500),
        ("500-1k", 500, 1_000),
        ("1k-5k", 1_000, 5_000),
        ("5k-10k", 5_000, 10_000),
        ("10k+", 10_000, float("inf")),
    ]

    table = Table(title="Residue Count Distribution")
    table.add_column("Bin", style="cyan")
    table.add_column("Range", style="dim")
    table.add_column("Count", justify="right")
    table.add_column("Percent", justify="right")

    total = len(entries)
    counts = list(entries.values())

    for name, low, high in bins:
        count = sum(1 for r in counts if low <= r < high)
        pct = count / total * 100 if total > 0 else 0
        high_str = f"{high:,}" if high != float("inf") else "+"
        range_str = f"{low:,} - {high_str}"
        table.add_row(name, range_str, f"{count:,}", f"{pct:.1f}%")

    table.add_section()
    table.add_row("Total", "", f"{total:,}", "100.0%")

    console.print()
    console.print(table)

    # Summary stats
    if counts:
        counts_sorted = sorted(counts)
        console.print(
            f"\n[dim]Min: {counts_sorted[0]}, "
            f"Max: {counts_sorted[-1]}, "
            f"Median: {counts_sorted[len(counts_sorted) // 2]}[/dim]"
        )


if __name__ == "__main__":
    app()
