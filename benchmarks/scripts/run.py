#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["rich>=13.0", "typer>=0.9"]
# ///
"""Run DSSP benchmarks on JSON input files.

Measures pure calculation time using dssp_zig --timing-json for machine-readable output.

Usage:
    ./run.py inputs/*.json.gz
    ./run.py inputs/ --iterations 10 --output results/bench.csv
    ./run.py inputs/ --compare-mkdssp
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass, field
from math import exp, fsum, log
from pathlib import Path
from statistics import mean, stdev
from typing import Annotated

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


@dataclass
class TimingResult:
    """Single run timing result."""

    residues: int = 0
    parse_ms: float = 0.0
    chain_breaks_ms: float = 0.0
    hydrogen_ms: float = 0.0
    geometry_ms: float = 0.0
    near_pairs_ms: float = 0.0
    hbond_ms: float = 0.0
    beta_sheet_ms: float = 0.0
    helix_ms: float = 0.0
    pp_helix_ms: float = 0.0
    accessibility_ms: float = 0.0
    calc_total_ms: float = 0.0

    @property
    def total_ms(self) -> float:
        return self.parse_ms + self.calc_total_ms


@dataclass
class BenchmarkResult:
    """Aggregated benchmark result for a file."""

    file: str
    residues: int
    iterations: int
    timings: list[TimingResult] = field(default_factory=list)

    def mean_timing(self) -> TimingResult:
        if not self.timings:
            return TimingResult()
        result = TimingResult(residues=self.residues)
        for attr in [
            "parse_ms",
            "chain_breaks_ms",
            "hydrogen_ms",
            "geometry_ms",
            "near_pairs_ms",
            "hbond_ms",
            "beta_sheet_ms",
            "helix_ms",
            "pp_helix_ms",
            "accessibility_ms",
            "calc_total_ms",
        ]:
            setattr(result, attr, mean(getattr(t, attr) for t in self.timings))
        return result

    def stdev_calc_total(self) -> float:
        if len(self.timings) < 2:
            return 0.0
        return stdev(t.calc_total_ms for t in self.timings)


# mkdssp outputs simpler timing (no per-step breakdown) - still uses regex
TIMING_PATTERN_MKDSSP = re.compile(
    r"TIMING: "
    r"residues=(\d+) "
    r"parse_ms=([\d.]+) "
    r"calc_total_ms=([\d.]+)"
)


def parse_timing_json(json_path: Path) -> TimingResult | None:
    """Parse timing output from dssp_zig --timing-json."""
    try:
        with open(json_path) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None

    dssp = data.get("dssp", {})
    return TimingResult(
        residues=data.get("residues", 0),
        parse_ms=data.get("parse_ms", 0.0),
        chain_breaks_ms=dssp.get("chain_breaks_ms", 0.0),
        hydrogen_ms=dssp.get("hydrogen_ms", 0.0),
        geometry_ms=dssp.get("geometry_ms", 0.0),
        near_pairs_ms=dssp.get("near_pairs_ms", 0.0),
        hbond_ms=dssp.get("hbond_ms", 0.0),
        beta_sheet_ms=dssp.get("beta_sheet_ms", 0.0),
        helix_ms=dssp.get("helix_ms", 0.0),
        pp_helix_ms=dssp.get("pp_helix_ms", 0.0),
        accessibility_ms=dssp.get("accessibility_ms", 0.0),
        calc_total_ms=dssp.get("total_ms", 0.0),
    )


def parse_timing_mkdssp(stderr: str) -> TimingResult | None:
    """Parse timing output from mkdssp --timing (regex-based)."""
    match = TIMING_PATTERN_MKDSSP.search(stderr)
    if not match:
        return None
    return TimingResult(
        residues=int(match.group(1)),
        parse_ms=float(match.group(2)),
        calc_total_ms=float(match.group(3)),
    )


def run_benchmark(
    dssp_path: Path,
    input_file: Path,
    iterations: int = 5,
    warmup: int = 1,
    *,
    is_mkdssp: bool = False,
) -> BenchmarkResult:
    """Run benchmark on a single input file."""
    result = BenchmarkResult(
        file=input_file.name,
        residues=0,
        iterations=iterations,
    )

    if is_mkdssp:
        # mkdssp uses --timing with regex parsing
        cmd = [str(dssp_path), "--timing", "--output-format", "dssp", str(input_file)]

        # Warmup runs
        for _ in range(warmup):
            subprocess.run(cmd, capture_output=True, check=True)

        # Timed runs
        for _ in range(iterations):
            proc = subprocess.run(cmd, capture_output=True, check=True)
            timing = parse_timing_mkdssp(proc.stderr.decode(errors="replace"))
            if timing:
                result.timings.append(timing)
                if result.residues == 0:
                    result.residues = timing.residues
    else:
        # dssp_zig uses --timing-json for machine-readable output
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
            timing_path = Path(tf.name)

        try:
            cmd = [
                str(dssp_path),
                str(input_file),
                "--timing-json",
                str(timing_path),
            ]

            # Warmup runs
            for _ in range(warmup):
                subprocess.run(cmd, capture_output=True, check=True)

            # Timed runs
            for _ in range(iterations):
                subprocess.run(cmd, capture_output=True, check=True)
                timing = parse_timing_json(timing_path)
                if timing:
                    result.timings.append(timing)
                    if result.residues == 0:
                        result.residues = timing.residues
        finally:
            timing_path.unlink(missing_ok=True)

    return result


def collect_input_files(paths: list[Path]) -> list[Path]:
    """Collect input files from paths, expanding directories."""
    files: list[Path] = []
    for path in paths:
        if path.is_dir():
            files.extend(path.glob("*.json.gz"))
            files.extend(path.glob("*.json"))
        elif path.exists():
            files.append(path)
        else:
            console.print(f"[yellow]Warning: {path} does not exist, skipping[/yellow]")
    return sorted(set(files))


def print_results_table(
    results: list[BenchmarkResult], *, title: str = "DSSP-Zig"
) -> None:
    """Print benchmark results in a formatted table."""
    table = Table(title=f"{title} Benchmark Results")
    table.add_column("File", style="cyan")
    table.add_column("Residues", justify="right")
    table.add_column("Calc(ms)", justify="right")
    table.add_column("StdDev", justify="right")
    table.add_column("Parse", justify="right")
    table.add_column("Access", justify="right")

    for r in results:
        m = r.mean_timing()
        table.add_row(
            r.file,
            str(r.residues),
            f"{m.calc_total_ms:.2f}",
            f"{r.stdev_calc_total():.2f}",
            f"{m.parse_ms:.2f}",
            f"{m.accessibility_ms:.2f}",
        )

    console.print()
    console.print(table)


def print_comparison_table(
    zig_results: list[BenchmarkResult], mkdssp_results: list[BenchmarkResult]
) -> None:
    """Print comparison between dssp_zig and mkdssp."""
    table = Table(title="Comparison: dssp_zig vs mkdssp (C++)")
    table.add_column("File", style="cyan")
    table.add_column("Residues", justify="right")
    table.add_column("Zig(ms)", justify="right")
    table.add_column("C++(ms)", justify="right")
    table.add_column("Speedup", justify="right", style="green")

    # Create lookup by file name
    mkdssp_by_file = {r.file: r for r in mkdssp_results}

    speedups: list[float] = []
    total_zig_ms = 0.0
    total_mkdssp_ms = 0.0

    for zig in zig_results:
        mkdssp = mkdssp_by_file.get(zig.file)
        if not mkdssp:
            console.print(
                f"[yellow]Warning: No mkdssp result for {zig.file}, skipping[/yellow]"
            )
            continue

        zig_ms = zig.mean_timing().calc_total_ms
        mkdssp_ms = mkdssp.mean_timing().calc_total_ms

        if zig_ms > 0:
            speedup = mkdssp_ms / zig_ms
            speedups.append(speedup)
            total_zig_ms += zig_ms
            total_mkdssp_ms += mkdssp_ms
            speedup_str = f"{speedup:.2f}x"
        else:
            speedup_str = "N/A"

        table.add_row(
            zig.file,
            str(zig.residues),
            f"{zig_ms:.2f}",
            f"{mkdssp_ms:.2f}",
            speedup_str,
        )

    console.print()
    console.print(table)

    # Print summary
    if speedups:
        # Geometric mean is appropriate for speedup ratios
        geometric_mean = exp(fsum(log(s) for s in speedups) / len(speedups))
        overall_speedup = total_mkdssp_ms / total_zig_ms if total_zig_ms > 0 else 0.0
        console.print()
        console.print(
            f"[bold]Overall:[/bold] {total_zig_ms:.2f}ms (Zig) vs "
            f"{total_mkdssp_ms:.2f}ms (C++) = "
            f"[green]{overall_speedup:.2f}x[/green] speedup"
        )
        console.print(f"[dim]Geometric mean speedup: {geometric_mean:.2f}x[/dim]")


def write_csv(results: list[BenchmarkResult], output_path: Path) -> None:
    """Write benchmark results to CSV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "file",
        "residues",
        "iterations",
        "calc_total_ms",
        "calc_stdev_ms",
        "parse_ms",
        "chain_breaks_ms",
        "hydrogen_ms",
        "geometry_ms",
        "near_pairs_ms",
        "hbond_ms",
        "beta_sheet_ms",
        "helix_ms",
        "pp_helix_ms",
        "accessibility_ms",
    ]

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            m = r.mean_timing()
            writer.writerow(
                {
                    "file": r.file,
                    "residues": r.residues,
                    "iterations": r.iterations,
                    "calc_total_ms": f"{m.calc_total_ms:.3f}",
                    "calc_stdev_ms": f"{r.stdev_calc_total():.3f}",
                    "parse_ms": f"{m.parse_ms:.3f}",
                    "chain_breaks_ms": f"{m.chain_breaks_ms:.3f}",
                    "hydrogen_ms": f"{m.hydrogen_ms:.3f}",
                    "geometry_ms": f"{m.geometry_ms:.3f}",
                    "near_pairs_ms": f"{m.near_pairs_ms:.3f}",
                    "hbond_ms": f"{m.hbond_ms:.3f}",
                    "beta_sheet_ms": f"{m.beta_sheet_ms:.3f}",
                    "helix_ms": f"{m.helix_ms:.3f}",
                    "pp_helix_ms": f"{m.pp_helix_ms:.3f}",
                    "accessibility_ms": f"{m.accessibility_ms:.3f}",
                }
            )

    console.print(f"[green]Results written to {output_path}[/green]")


def write_comparison_csv(
    zig_results: list[BenchmarkResult],
    mkdssp_results: list[BenchmarkResult],
    output_path: Path,
) -> None:
    """Write comparison results to CSV."""
    output_path.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "file",
        "residues",
        "iterations",
        "zig_calc_ms",
        "zig_stdev_ms",
        "mkdssp_calc_ms",
        "mkdssp_stdev_ms",
        "speedup",
    ]

    mkdssp_by_file = {r.file: r for r in mkdssp_results}

    with open(output_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for zig in zig_results:
            mkdssp = mkdssp_by_file.get(zig.file)
            if not mkdssp:
                continue

            zig_ms = zig.mean_timing().calc_total_ms
            mkdssp_ms = mkdssp.mean_timing().calc_total_ms
            speedup = mkdssp_ms / zig_ms if zig_ms > 0 else 0.0

            writer.writerow(
                {
                    "file": zig.file,
                    "residues": zig.residues,
                    "iterations": zig.iterations,
                    "zig_calc_ms": f"{zig_ms:.3f}",
                    "zig_stdev_ms": f"{zig.stdev_calc_total():.3f}",
                    "mkdssp_calc_ms": f"{mkdssp_ms:.3f}",
                    "mkdssp_stdev_ms": f"{mkdssp.stdev_calc_total():.3f}",
                    "speedup": f"{speedup:.3f}",
                }
            )

    console.print(f"[green]Comparison results written to {output_path}[/green]")


def find_mkdssp_binary() -> Path | None:
    """Find mkdssp binary in external directory."""
    script_dir = Path(__file__).parent.parent
    candidates = [
        script_dir.joinpath("external", "dssp-bench", "build", "mkdssp"),
        script_dir.joinpath("external", "dssp-bench", "mkdssp"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


@app.command()
def benchmark(
    inputs: Annotated[
        list[Path],
        typer.Argument(help="Input JSON files or directories"),
    ],
    dssp: Annotated[
        Path,
        typer.Option("--dssp", "-d", help="Path to dssp_zig binary"),
    ] = Path("zig-out/bin/dssp_zig"),
    iterations: Annotated[
        int,
        typer.Option("--iterations", "-n", help="Number of iterations per file"),
    ] = 5,
    warmup: Annotated[
        int,
        typer.Option("--warmup", help="Number of warmup iterations"),
    ] = 1,
    output: Annotated[
        Path | None,
        typer.Option("--output", "-o", help="Output CSV file for results"),
    ] = None,
    compare_mkdssp: Annotated[
        bool,
        typer.Option("--compare-mkdssp", help="Also run mkdssp (C++) for comparison"),
    ] = False,
    mkdssp: Annotated[
        Path | None,
        typer.Option("--mkdssp", help="Path to mkdssp binary"),
    ] = None,
    output_comparison: Annotated[
        Path | None,
        typer.Option(
            "--output-comparison", help="Output CSV file for comparison results"
        ),
    ] = None,
) -> None:
    """Run DSSP benchmarks on JSON input files."""
    # Validate argument combinations
    if output_comparison and not compare_mkdssp:
        console.print("[red]Error: --output-comparison requires --compare-mkdssp[/red]")
        raise typer.Exit(1)

    # Resolve dssp_zig path relative to project root
    dssp_path = dssp
    if not dssp_path.is_absolute():
        # Try relative to script location first
        script_dir = Path(__file__).parent.parent.parent
        candidate = script_dir.joinpath(dssp_path)
        if candidate.exists():
            dssp_path = candidate

    if not dssp_path.exists():
        console.print(f"[red]Error: dssp_zig not found at {dssp_path}[/red]")
        console.print("[dim]Build with: zig build[/dim]")
        raise typer.Exit(1)

    # Find mkdssp if comparison requested
    mkdssp_path = None
    if compare_mkdssp:
        mkdssp_path = mkdssp or find_mkdssp_binary()
        if not mkdssp_path or not mkdssp_path.exists():
            console.print("[yellow]Warning: mkdssp not found. Build with:[/yellow]")
            console.print(
                "[dim]  cd benchmarks/external && "
                "git clone https://github.com/N283T/dssp-bench.git[/dim]"
            )
            console.print(
                "[dim]  cd dssp-bench && mkdir build && cd build && "
                "cmake .. && make -j[/dim]"
            )
            mkdssp_path = None

    # Collect input files
    input_files = collect_input_files(inputs)
    if not input_files:
        console.print("[red]Error: No input files found[/red]")
        raise typer.Exit(1)

    console.print(f"Found [cyan]{len(input_files)}[/cyan] input files\n")

    zig_results: list[BenchmarkResult] = []
    mkdssp_results: list[BenchmarkResult] = []

    # Run benchmarks
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        MofNCompleteColumn(),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Benchmarking (Zig)", total=len(input_files))

        for input_file in input_files:
            try:
                result = run_benchmark(
                    dssp_path,
                    input_file,
                    iterations=iterations,
                    warmup=warmup,
                )
                zig_results.append(result)
            except subprocess.CalledProcessError as e:
                stderr_msg = e.stderr.decode(errors="replace") if e.stderr else ""
                console.print(
                    f"[red]Error processing {input_file.name}: {stderr_msg}[/red]"
                )
            progress.advance(task)

    # Run mkdssp benchmarks if requested
    if mkdssp_path:
        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
            console=console,
        ) as progress:
            task = progress.add_task("Benchmarking (C++)", total=len(input_files))

            for input_file in input_files:
                try:
                    result = run_benchmark(
                        mkdssp_path,
                        input_file,
                        iterations=iterations,
                        warmup=warmup,
                        is_mkdssp=True,
                    )
                    mkdssp_results.append(result)
                except subprocess.CalledProcessError as e:
                    stderr_msg = e.stderr.decode(errors="replace") if e.stderr else ""
                    console.print(
                        f"[red]Error processing {input_file.name} (C++): "
                        f"{stderr_msg}[/red]"
                    )
                progress.advance(task)

    # Print and save results
    if zig_results:
        print_results_table(zig_results, title="DSSP-Zig")
        if output:
            write_csv(zig_results, output)

    if mkdssp_results:
        print_results_table(mkdssp_results, title="mkdssp (C++)")

    if zig_results and mkdssp_results:
        print_comparison_table(zig_results, mkdssp_results)
        if output_comparison:
            write_comparison_csv(zig_results, mkdssp_results, output_comparison)

    console.print("\n[green]Done![/green]")


if __name__ == "__main__":
    app()
