#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["rich", "typer"]
# ///
"""Stratified sampling of benchmark structures by residue count.

Reads an index file and performs stratified sampling based on residue count bins.
Uses logarithmic scale bins to ensure representation across all size ranges.

Usage:
    # Analyze distribution
    ./sample.py benchmarks/inputs/index.json --analyze

    # Generate sample
    ./sample.py benchmarks/inputs/index.json \\
        --target 1000 --seed 42 --output benchmarks/samples/stratified_1k.json
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

app = typer.Typer(help="Stratified sampling of benchmark structures")
console = Console()

# Logarithmic scale bins (residue count ranges)
BINS = [
    ("0-100", 0, 100),
    ("100-500", 100, 500),
    ("500-1k", 500, 1_000),
    ("1k-5k", 1_000, 5_000),
    ("5k-10k", 5_000, 10_000),
    ("10k+", 10_000, float("inf")),
]

# Bins considered "rare" - take all samples from these
RARE_BINS = {"5k-10k", "10k+"}


def load_index(index_path: Path) -> dict[str, int]:
    """Load index file and return entries dict."""
    data = json.loads(index_path.read_text())
    return data.get("entries", {})


def categorize_by_bin(entries: dict[str, int]) -> dict[str, list[str]]:
    """Categorize entries into bins based on residue count."""
    bins: dict[str, list[str]] = {name: [] for name, _, _ in BINS}

    for pdb_id, n_residues in entries.items():
        for name, low, high in BINS:
            if low <= n_residues < high:
                bins[name].append(pdb_id)
                break

    return bins


def analyze_distribution(entries: dict[str, int]) -> None:
    """Display distribution analysis."""
    bins = categorize_by_bin(entries)

    table = Table(title="Residue Count Distribution")
    table.add_column("Bin", style="cyan")
    table.add_column("Range", style="dim")
    table.add_column("Count", justify="right")
    table.add_column("Percent", justify="right")
    table.add_column("Status", style="dim")

    total = len(entries)

    for name, low, high in BINS:
        count = len(bins[name])
        pct = count / total * 100 if total > 0 else 0
        high_str = f"{high:,}" if high != float("inf") else "+"
        range_str = f"{low:,} - {high_str}"
        status = "rare" if name in RARE_BINS else ""
        table.add_row(name, range_str, f"{count:,}", f"{pct:.1f}%", status)

    table.add_section()
    table.add_row("Total", "", f"{total:,}", "100.0%", "")

    console.print(table)


def stratified_sample(
    entries: dict[str, int],
    target: int,
    seed: int,
) -> tuple[list[str], dict[str, dict[str, int]]]:
    """Perform stratified sampling.

    Strategy:
    - Rare bins (5k+ residues): Take all samples
    - Other bins: Proportional sampling from remaining target

    Returns:
        (samples, distribution) where distribution maps bin name to
        {"total": n, "sampled": m}
    """
    rng = random.Random(seed)
    bins = categorize_by_bin(entries)

    # Calculate rare bin contribution
    rare_samples: list[str] = []
    for name in RARE_BINS:
        rare_samples.extend(bins[name])

    remaining_target = max(0, target - len(rare_samples))

    # Calculate proportional sampling for non-rare bins
    non_rare_bins = {name: ids for name, ids in bins.items() if name not in RARE_BINS}
    non_rare_total = sum(len(ids) for ids in non_rare_bins.values())

    samples: list[str] = list(rare_samples)
    distribution: dict[str, dict[str, int]] = {}

    for name, _, _ in BINS:
        bin_ids = bins[name]
        total = len(bin_ids)

        if name in RARE_BINS:
            # Take all from rare bins
            sampled = total
        else:
            # Proportional sampling
            if non_rare_total > 0:
                proportion = len(bin_ids) / non_rare_total
                sample_count = round(remaining_target * proportion)
                # Ensure we don't sample more than available
                sample_count = min(sample_count, len(bin_ids))
                sampled_ids = rng.sample(bin_ids, sample_count)
                samples.extend(sampled_ids)
                sampled = sample_count
            else:
                sampled = 0

        distribution[name] = {"total": total, "sampled": sampled}

    # Shuffle final list for randomized order
    rng.shuffle(samples)

    return samples, distribution


@app.command()
def main(
    index_path: Annotated[
        Path,
        typer.Argument(help="Path to index.json file"),
    ],
    analyze: Annotated[
        bool,
        typer.Option("--analyze", "-a", help="Show distribution analysis only"),
    ] = False,
    target: Annotated[
        int,
        typer.Option("--target", "-n", help="Target sample size"),
    ] = 1_000,
    seed: Annotated[
        int,
        typer.Option("--seed", "-s", help="Random seed for reproducibility"),
    ] = 42,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output sample file path"),
    ] = None,
) -> None:
    """Perform stratified sampling based on residue count bins."""
    if not index_path.exists():
        console.print(f"[red]Error:[/red] Index file not found: {index_path}")
        raise typer.Exit(1)

    # Load index
    console.print(f"Loading [cyan]{index_path}[/cyan]...")
    entries = load_index(index_path)
    console.print(f"Loaded [cyan]{len(entries):,}[/cyan] entries\n")

    # Analyze mode
    if analyze:
        analyze_distribution(entries)
        return

    # Validate target
    if target <= 0:
        console.print("[red]Error:[/red] Target must be positive")
        raise typer.Exit(1)

    if target > len(entries):
        console.print(
            f"[yellow]Warning:[/yellow] Target {target:,} "
            f"exceeds total {len(entries):,}"
        )
        target = len(entries)

    # Perform sampling
    samples, distribution = stratified_sample(entries, target, seed)

    # Display distribution
    table = Table(title=f"Stratified Sample (target={target:,}, seed={seed})")
    table.add_column("Bin", style="cyan")
    table.add_column("Total", justify="right")
    table.add_column("Sampled", justify="right")
    table.add_column("Rate", justify="right")

    for name, _, _ in BINS:
        dist = distribution[name]
        rate = dist["sampled"] / dist["total"] * 100 if dist["total"] > 0 else 0
        table.add_row(
            name,
            f"{dist['total']:,}",
            f"{dist['sampled']:,}",
            f"{rate:.1f}%",
        )

    table.add_section()
    total_entries = sum(d["total"] for d in distribution.values())
    table.add_row("Total", f"{total_entries:,}", f"{len(samples):,}", "")

    console.print(table)

    # Save output
    if output is None:
        console.print("\n[dim]Use --output to save samples to file[/dim]")
        return

    # Ensure output directory exists
    output.parent.mkdir(parents=True, exist_ok=True)

    sample_data = {
        "version": 1,
        "created": datetime.now(timezone.utc).isoformat(),
        "parameters": {
            "target": target,
            "seed": seed,
            "source": str(index_path),
        },
        "distribution": distribution,
        "total_sampled": len(samples),
        "samples": samples,
    }

    output.write_text(json.dumps(sample_data, indent=2))
    console.print(f"\n[green]Saved:[/green] {output}")
    console.print(f"  Samples: [cyan]{len(samples):,}[/cyan]")


if __name__ == "__main__":
    app()
