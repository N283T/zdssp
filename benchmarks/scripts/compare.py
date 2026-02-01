#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["rich>=13.0", "typer>=0.9"]
# ///
"""Compare DSSP outputs between dssp_zig and mkdssp.

Runs both tools on the same input files and compares their JSON outputs,
focusing on secondary structure assignments.

Usage:
    # Compare single file
    ./compare.py benchmarks/inputs/101m.json

    # Compare all files in directory
    ./compare.py benchmarks/inputs/ --output-dir benchmarks/results/comparison

    # Compare with detailed diff output
    ./compare.py benchmarks/inputs/101m.json --verbose

    # Compare from pre-saved benchmark outputs (no re-running)
    ./compare.py --zig-cache results/zig --mkdssp-cache results/mkdssp
"""

from __future__ import annotations

import csv
import json
import subprocess
import tempfile
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn
from rich.table import Table

console = Console()
app = typer.Typer(help=__doc__)

# H-bond patterns (i±3, i±4, i±5 for helices) can propagate SS differences
# from near-threshold residues to their neighbors
NEAR_THRESHOLD_NEIGHBOR_RANGE = 5


@dataclass(slots=True)
class SSDiff:
    """A single secondary structure difference."""

    residue_id: str  # "chain:seq_id" format
    compound_id: str
    zig_ss: str
    mkdssp_ss: str
    near_threshold: bool


@dataclass
class ComparisonResult:
    """Result of comparing two DSSP outputs."""

    file: str
    residues: int
    ss_matches: int
    ss_diffs: list[SSDiff] = field(default_factory=list)
    acc_diffs: int = 0
    hbond_diffs: int = 0
    error: str | None = None

    @property
    def ss_match_rate(self) -> float:
        if self.residues == 0:
            return 0.0
        return self.ss_matches / self.residues * 100

    @property
    def is_perfect(self) -> bool:
        return self.ss_matches == self.residues and self.error is None

    @property
    def near_threshold_diffs(self) -> int:
        """Count of differences at near-threshold residues (expected)."""
        return sum(1 for d in self.ss_diffs if d.near_threshold)

    @property
    def unexpected_diffs(self) -> int:
        """Count of differences NOT at near-threshold residues (investigate)."""
        return sum(1 for d in self.ss_diffs if not d.near_threshold)


def get_binary_paths() -> tuple[Path, Path]:
    """Get paths to dssp_zig and mkdssp binaries."""
    root = Path(__file__).parent.parent.parent
    zig_binary = root / "zig-out" / "bin" / "dssp_zig"
    mkdssp_binary = root / "benchmarks" / "external" / "dssp-bench" / "build" / "mkdssp"
    return zig_binary, mkdssp_binary


def run_dssp_zig(input_file: Path, output_file: Path) -> bool:
    """Run dssp_zig and save JSON output."""
    zig_binary, _ = get_binary_paths()
    cmd = [str(zig_binary), str(input_file), "-f", "json", "-o", str(output_file)]
    try:
        subprocess.run(cmd, capture_output=True, check=True)
        return True
    except subprocess.CalledProcessError:
        return False


def run_mkdssp(input_file: Path, output_file: Path) -> bool:
    """Run mkdssp and save JSON output."""
    _, mkdssp_binary = get_binary_paths()
    cmd = [
        str(mkdssp_binary),
        "--output-format",
        "json",
        str(input_file),
        str(output_file),
    ]
    try:
        subprocess.run(cmd, capture_output=True, check=True)
        return True
    except subprocess.CalledProcessError:
        return False


def compare_outputs(zig_json: dict, mkdssp_json: dict) -> ComparisonResult:
    """Compare two DSSP JSON outputs."""
    zig_res = zig_json.get("residues", [])
    mkdssp_res = mkdssp_json.get("residues", [])

    if len(zig_res) != len(mkdssp_res):
        return ComparisonResult(
            file="",
            residues=len(zig_res),
            ss_matches=0,
            error=f"Residue count mismatch: zig={len(zig_res)}, "
            f"mkdssp={len(mkdssp_res)}",
        )

    ss_matches = 0
    ss_diffs: list[SSDiff] = []
    acc_diffs = 0
    hbond_diffs = 0

    # Build set of near-threshold residue indices for neighbor checking
    # SS differences can propagate from nearby residues with threshold-boundary H-bonds
    near_threshold_indices: set[int] = set()
    for i, z in enumerate(zig_res):
        if z.get("near_threshold", False):
            near_threshold_indices.add(i)

    for i, (z, m) in enumerate(zip(zig_res, mkdssp_res, strict=True)):
        # Secondary structure
        z_ss = z.get("secondary_structure", "?")
        m_ss = m.get("secondary_structure", "?")
        if z_ss == m_ss:
            ss_matches += 1
        else:
            chain_id = z.get("chain_id", "?")
            seq_id = z.get("seq_id", i)
            residue_id = f"{chain_id}:{seq_id}"

            # Check if this residue OR any neighbor is near-threshold
            # SS differences can propagate from nearby residues with threshold-boundary H-bonds
            is_near_threshold = z.get("near_threshold", False)
            if not is_near_threshold:
                is_near_threshold = any(
                    (i + offset) in near_threshold_indices
                    for offset in range(
                        -NEAR_THRESHOLD_NEIGHBOR_RANGE,
                        NEAR_THRESHOLD_NEIGHBOR_RANGE + 1,
                    )
                )

            ss_diffs.append(
                SSDiff(
                    residue_id=residue_id,
                    compound_id=z.get("compound_id", "?"),
                    zig_ss=z_ss,
                    mkdssp_ss=m_ss,
                    near_threshold=is_near_threshold,
                )
            )

        # Accessibility (allow 10% difference)
        z_acc = z.get("accessibility", 0)
        m_acc = m.get("accessibility", 0)
        if abs(z_acc - m_acc) > max(z_acc, m_acc) * 0.1 + 1:
            acc_diffs += 1

        # Hydrogen bonds
        for hb in ["donor_0", "donor_1", "acceptor_0", "acceptor_1"]:
            z_hb = z.get("hbonds", {}).get(hb, {}).get("residue")
            m_hb = m.get("hbonds", {}).get(hb, {}).get("residue")
            if z_hb != m_hb:
                hbond_diffs += 1

    return ComparisonResult(
        file="",
        residues=len(zig_res),
        ss_matches=ss_matches,
        ss_diffs=ss_diffs,
        acc_diffs=acc_diffs,
        hbond_diffs=hbond_diffs,
    )


def compare_file(input_file: Path) -> ComparisonResult:
    """Compare dssp_zig and mkdssp outputs for a single file."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        zig_out = tmp / "zig.json"
        mkdssp_out = tmp / "mkdssp.json"

        # Run both tools
        if not run_dssp_zig(input_file, zig_out):
            return ComparisonResult(
                file=input_file.name,
                residues=0,
                ss_matches=0,
                error="dssp_zig failed",
            )

        if not run_mkdssp(input_file, mkdssp_out):
            return ComparisonResult(
                file=input_file.name,
                residues=0,
                ss_matches=0,
                error="mkdssp failed",
            )

        # Load and compare
        try:
            with open(zig_out) as f:
                zig_json = json.load(f)
            with open(mkdssp_out) as f:
                mkdssp_json = json.load(f)
        except json.JSONDecodeError as e:
            return ComparisonResult(
                file=input_file.name,
                residues=0,
                ss_matches=0,
                error=f"JSON parse error: {e}",
            )

        result = compare_outputs(zig_json, mkdssp_json)
        result.file = input_file.name
        return result


def compare_file_wrapper(input_file: Path) -> ComparisonResult:
    """Wrapper for ProcessPoolExecutor."""
    try:
        return compare_file(input_file)
    except Exception as e:
        return ComparisonResult(
            file=input_file.name,
            residues=0,
            ss_matches=0,
            error=str(e),
        )


def compare_cached_file(zig_file: Path, mkdssp_file: Path) -> ComparisonResult:
    """Compare pre-saved DSSP outputs from cache."""
    name = zig_file.stem
    if name.endswith(".dssp"):
        name = name[:-5]

    if not zig_file.exists():
        return ComparisonResult(
            file=name,
            residues=0,
            ss_matches=0,
            error=f"zig output not found: {zig_file}",
        )
    if not mkdssp_file.exists():
        return ComparisonResult(
            file=name,
            residues=0,
            ss_matches=0,
            error=f"mkdssp output not found: {mkdssp_file}",
        )

    try:
        with open(zig_file) as f:
            zig_json = json.load(f)
        with open(mkdssp_file) as f:
            mkdssp_json = json.load(f)
    except json.JSONDecodeError as e:
        return ComparisonResult(
            file=name, residues=0, ss_matches=0, error=f"JSON parse error: {e}"
        )
    except OSError as e:
        return ComparisonResult(
            file=name, residues=0, ss_matches=0, error=f"File read error: {e}"
        )

    result = compare_outputs(zig_json, mkdssp_json)
    result.file = name
    return result


def compare_cached_wrapper(args: tuple[Path, Path]) -> ComparisonResult:
    """Wrapper for ProcessPoolExecutor."""
    try:
        return compare_cached_file(args[0], args[1])
    except Exception as e:
        name = args[0].stem
        if name.endswith(".dssp"):
            name = name[:-5]
        return ComparisonResult(file=name, residues=0, ss_matches=0, error=str(e))


def collect_input_files(paths: list[Path]) -> list[Path]:
    """Collect input files from paths."""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(path.glob("*.json.gz"))
            files.extend(path.glob("*.json"))
        elif path.exists():
            files.append(path)
    return sorted(set(files))


@app.command()
def compare(
    inputs: Annotated[
        list[Path] | None,
        typer.Argument(help="Input JSON files or directories"),
    ] = None,
    workers: Annotated[
        int,
        typer.Option("--workers", "-w", help="Number of parallel workers"),
    ] = 4,
    verbose: Annotated[
        bool,
        typer.Option("--verbose", "-v", help="Show detailed differences"),
    ] = False,
    output_csv: Annotated[
        Path | None,
        typer.Option("--output-csv", "-o", help="Save results to CSV"),
    ] = None,
    zig_cache: Annotated[
        Path | None,
        typer.Option("--zig-cache", help="zig benchmark output dir (with outputs/)"),
    ] = None,
    mkdssp_cache: Annotated[
        Path | None,
        typer.Option(
            "--mkdssp-cache", help="mkdssp benchmark output dir (with outputs/)"
        ),
    ] = None,
) -> None:
    """Compare dssp_zig and mkdssp outputs."""
    results: list[ComparisonResult] = []

    # Validate cache options - both must be provided together
    if bool(zig_cache) != bool(mkdssp_cache):
        console.print(
            "[red]Error:[/red] Both --zig-cache and --mkdssp-cache must be provided"
        )
        raise typer.Exit(1)

    if zig_cache and mkdssp_cache:
        if inputs:
            console.print(
                "[yellow]Warning:[/yellow] --zig-cache/--mkdssp-cache provided, "
                "ignoring positional input files"
            )
        # Compare from cached files
        zig_dir = zig_cache / "outputs"
        mkdssp_dir = mkdssp_cache / "outputs"

        if not zig_dir.exists():
            console.print(
                f"[red]Error:[/red] zig output directory not found: {zig_dir}"
            )
            raise typer.Exit(1)
        if not mkdssp_dir.exists():
            console.print(
                f"[red]Error:[/red] mkdssp output directory not found: {mkdssp_dir}"
            )
            raise typer.Exit(1)

        # Find all zig output files
        zig_files = sorted(zig_dir.glob("*.dssp.json"))
        if not zig_files:
            console.print(f"[red]Error:[/red] No .dssp.json files found in {zig_dir}")
            raise typer.Exit(1)

        # Build pairs of (zig_file, mkdssp_file)
        file_pairs: list[tuple[Path, Path]] = []
        for zig_file in zig_files:
            mkdssp_file = mkdssp_dir / zig_file.name
            file_pairs.append((zig_file, mkdssp_file))

        console.print(f"Comparing [cyan]{len(file_pairs)}[/cyan] cached outputs...\n")

        if len(file_pairs) == 1:
            result = compare_cached_file(file_pairs[0][0], file_pairs[0][1])
            results.append(result)
        else:
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("{task.completed}/{task.total}"),
                console=console,
            ) as progress:
                task = progress.add_task("Comparing", total=len(file_pairs))

                with ProcessPoolExecutor(max_workers=workers) as executor:
                    futures = {
                        executor.submit(compare_cached_wrapper, pair): pair
                        for pair in file_pairs
                    }

                    for future in as_completed(futures):
                        result = future.result()
                        results.append(result)
                        progress.advance(task)
    else:
        # Original behavior: run tools and compare
        if not inputs:
            console.print("[red]Error:[/red] No input files specified")
            console.print("[dim]Use --from-cache or provide input files[/dim]")
            raise typer.Exit(1)

        # Check binaries exist
        zig_binary, mkdssp_binary = get_binary_paths()
        if not zig_binary.exists():
            console.print(f"[red]Error:[/red] dssp_zig not found at {zig_binary}")
            console.print("[dim]Build with: zig build -Doptimize=ReleaseFast[/dim]")
            raise typer.Exit(1)
        if not mkdssp_binary.exists():
            console.print(f"[red]Error:[/red] mkdssp not found at {mkdssp_binary}")
            raise typer.Exit(1)

        # Collect files
        input_files = collect_input_files(inputs)
        if not input_files:
            console.print("[red]Error:[/red] No input files found")
            raise typer.Exit(1)

        console.print(f"Comparing [cyan]{len(input_files)}[/cyan] files...\n")

        if len(input_files) == 1:
            # Single file - no progress bar needed
            result = compare_file(input_files[0])
            results.append(result)
        else:
            # Multiple files - use progress bar and parallel execution
            with Progress(
                SpinnerColumn(),
                TextColumn("[progress.description]{task.description}"),
                BarColumn(),
                TextColumn("{task.completed}/{task.total}"),
                console=console,
            ) as progress:
                task = progress.add_task("Comparing", total=len(input_files))

                with ProcessPoolExecutor(max_workers=workers) as executor:
                    futures = {
                        executor.submit(compare_file_wrapper, f): f for f in input_files
                    }

                    for future in as_completed(futures):
                        result = future.result()
                        results.append(result)
                        progress.advance(task)

    # Sort by file name
    results.sort(key=lambda r: r.file)

    # Summary statistics
    total_files = len(results)
    perfect_matches = sum(1 for r in results if r.is_perfect)
    errors = sum(1 for r in results if r.error)
    total_residues = sum(r.residues for r in results)
    total_ss_matches = sum(r.ss_matches for r in results)

    # Print summary table
    console.print()
    table = Table(title="Comparison Summary")
    table.add_column("Metric", style="cyan")
    table.add_column("Value", justify="right")

    table.add_row("Files compared", f"{total_files:,}")
    table.add_row("Perfect SS matches", f"[green]{perfect_matches:,}[/green]")
    if errors > 0:
        table.add_row("Errors", f"[red]{errors:,}[/red]")
    table.add_row("Total residues", f"{total_residues:,}")
    ss_rate = total_ss_matches / total_residues * 100 if total_residues > 0 else 0.0
    table.add_row("SS match rate", f"{ss_rate:.2f}%")

    console.print(table)

    # Show files with differences
    diff_results = [r for r in results if not r.is_perfect and not r.error]
    if diff_results:
        # Calculate totals for near-threshold vs unexpected
        total_near_threshold = sum(r.near_threshold_diffs for r in diff_results)
        total_unexpected = sum(r.unexpected_diffs for r in diff_results)

        console.print(
            f"\n[yellow]{len(diff_results)} files with SS differences:[/yellow]"
        )
        for r in diff_results[:20]:
            # Show file summary with breakdown
            near_th = r.near_threshold_diffs
            unexpected = r.unexpected_diffs
            if unexpected > 0:
                status = f"[red]{unexpected} unexpected[/red]"
                if near_th > 0:
                    status += f", {near_th} near-threshold"
            else:
                status = f"[dim]{near_th} near-threshold[/dim]"

            console.print(f"  {r.file}: {r.ss_match_rate:.1f}% ({status})")
            if verbose and r.ss_diffs:
                for diff in r.ss_diffs[:5]:
                    if diff.near_threshold:
                        marker = "[dim]⚠️ near threshold[/dim]"
                    else:
                        marker = "[red]❌ unexpected[/red]"
                    console.print(
                        f"    Res {diff.residue_id} ({diff.compound_id}): "
                        f"zig={diff.zig_ss!r}, mkdssp={diff.mkdssp_ss!r} {marker}"
                    )
                if len(r.ss_diffs) > 5:
                    console.print(f"    ... and {len(r.ss_diffs) - 5} more")
        if len(diff_results) > 20:
            console.print(f"  ... and {len(diff_results) - 20} more files")

        # Summary of difference types
        console.print()
        if total_unexpected > 0:
            console.print(
                f"  [red]Unexpected differences: {total_unexpected}[/red] (investigate)"
            )
        if total_near_threshold > 0:
            console.print(
                f"  [dim]Near-threshold differences: {total_near_threshold}[/dim] "
                "(floating-point precision)"
            )

    # Show errors
    error_results = [r for r in results if r.error]
    if error_results:
        console.print(f"\n[red]{len(error_results)} files with errors:[/red]")
        for r in error_results[:10]:
            console.print(f"  {r.file}: {r.error}")
        if len(error_results) > 10:
            console.print(f"  ... and {len(error_results) - 10} more")

    # Save to CSV if requested
    if output_csv:
        output_csv.parent.mkdir(parents=True, exist_ok=True)
        with open(output_csv, "w", newline="") as f:
            writer = csv.DictWriter(
                f,
                fieldnames=[
                    "file",
                    "residues",
                    "ss_matches",
                    "ss_match_rate",
                    "near_threshold_diffs",
                    "unexpected_diffs",
                    "acc_diffs",
                    "hbond_diffs",
                    "error",
                ],
            )
            writer.writeheader()
            for r in results:
                writer.writerow(
                    {
                        "file": r.file,
                        "residues": r.residues,
                        "ss_matches": r.ss_matches,
                        "ss_match_rate": f"{r.ss_match_rate:.2f}",
                        "near_threshold_diffs": r.near_threshold_diffs,
                        "unexpected_diffs": r.unexpected_diffs,
                        "acc_diffs": r.acc_diffs,
                        "hbond_diffs": r.hbond_diffs,
                        "error": r.error or "",
                    }
                )
        console.print(f"\n[green]Results saved to:[/green] {output_csv}")

    console.print("\n[green]Done![/green]")


if __name__ == "__main__":
    app()
