#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["rich>=13.0", "typer>=0.9"]
# ///
"""DSSP benchmark runner.

Runs benchmark for a single tool with configurable thread counts.
Results are saved to CSV with execution config in JSON.

Usage:
    # Run on all files in input directory
    ./run.py --tool zig --threads 1-10 --input-dir benchmarks/inputs/

    # Run on stratified sample (from sample.py output)
    ./run.py --tool zig --threads 1-10 \\
        --input-dir benchmarks/inputs/ \\
        --sample-file benchmarks/samples/stratified_1k.json

    # Run mkdssp benchmark (2 threads fixed)
    ./run.py --tool mkdssp --input-dir benchmarks/inputs/

    # Single run for testing
    ./run.py --tool zig --threads 1 --runs 1 --input-dir benchmarks/inputs/

Output:
    benchmarks/results/{tool}/
    ├── config.json   # System info and parameters
    ├── results.csv   # Benchmark results
    └── outputs/      # DSSP outputs (if --save-outputs)
"""

from __future__ import annotations

import csv
import json
import os
import platform
import subprocess
import tempfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from statistics import mean, stdev
from typing import Annotated

import typer
from rich.console import Console
from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn

app = typer.Typer(help=__doc__)
console = Console()

TOOLS = ["zig", "mkdssp"]


def scan_input_directory(input_dir: Path) -> list[str]:
    """Scan directory for .json/.json.gz files and return PDB IDs.

    Uses os.scandir for fast scanning of large directories.
    """
    entries = []
    with os.scandir(input_dir) as it:
        for entry in it:
            if entry.is_file() and (
                entry.name.endswith(".json.gz") or entry.name.endswith(".json")
            ):
                entries.append(entry.name)

    # Sort by name
    entries.sort()

    pdb_ids = []
    for filename in entries:
        if filename.endswith(".json.gz"):
            pdb_id = filename[:-8]  # Remove .json.gz
        else:
            pdb_id = filename[:-5]  # Remove .json
        pdb_ids.append(pdb_id)

    return pdb_ids


def load_sample_file(sample_path: Path) -> list[str]:
    """Load sample file and return list of PDB IDs."""
    try:
        with open(sample_path) as f:
            data = json.load(f)
    except json.JSONDecodeError as e:
        raise ValueError(f"Invalid JSON in sample file {sample_path}: {e}") from e
    if "samples" not in data:
        raise ValueError(f"Invalid sample file: missing 'samples' key in {sample_path}")
    return data["samples"]


def get_input_file_path(input_dir: Path, pdb_id: str) -> Path | None:
    """Get input file path for a PDB ID, trying .json.gz then .json."""
    json_gz = input_dir / f"{pdb_id}.json.gz"
    if json_gz.exists():
        return json_gz
    json_file = input_dir / f"{pdb_id}.json"
    if json_file.exists():
        return json_file
    return None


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
    threads: int = 1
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


def get_system_info() -> dict:
    """Get system information."""
    info = {
        "os": platform.system(),
        "os_version": platform.release(),
        "arch": platform.machine(),
        "cpu_cores": os.cpu_count() or 1,
    }

    if platform.system() == "Darwin":
        try:
            result = subprocess.run(
                ["sysctl", "-n", "machdep.cpu.brand_string"],
                capture_output=True,
                text=True,
            )
            if result.returncode == 0:
                info["cpu_model"] = result.stdout.strip()
            result = subprocess.run(
                ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True
            )
            if result.returncode == 0:
                info["memory_gb"] = int(result.stdout.strip()) // (1024**3)
        except Exception:
            pass

    return info


def parse_threads(threads_str: str) -> list[int]:
    """Parse thread specification like '1-10' or '1,4,8'."""
    result = []
    for part in threads_str.split(","):
        if "-" in part:
            start, end = part.split("-", 1)
            result.extend(range(int(start), int(end) + 1))
        else:
            result.append(int(part))
    return sorted(set(result))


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


def parse_timing_json_mkdssp(json_path: Path) -> TimingResult | None:
    """Parse timing output from mkdssp --timing-json (simpler format)."""
    try:
        with open(json_path) as f:
            data = json.load(f)
    except (OSError, json.JSONDecodeError):
        return None

    return TimingResult(
        residues=data.get("residues", 0),
        parse_ms=data.get("parse_ms", 0.0),
        calc_total_ms=data.get("calc_total_ms", 0.0),
    )


def get_binary_path(tool: str) -> Path:
    """Get binary path for a tool."""
    root = Path(__file__).parent.parent.parent

    if tool == "zig":
        return root / "zig-out" / "bin" / "dssp_zig"
    elif tool == "mkdssp":
        return root / "benchmarks" / "external" / "dssp-bench" / "build" / "mkdssp"
    else:
        raise ValueError(f"Unknown tool: {tool}")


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


def run_zig(
    input_file: Path,
    timing_path: Path,
    n_threads: int = 1,
    output_path: Path | None = None,
) -> TimingResult | None:
    """Run dssp_zig benchmark. Returns TimingResult or None on failure."""
    binary = get_binary_path("zig")
    if not binary.exists():
        raise FileNotFoundError(f"dssp_zig binary not found: {binary}")

    cmd = [
        str(binary),
        str(input_file),
        "--timing-json",
        str(timing_path),
        f"--n-threads={n_threads}",
    ]
    if output_path:
        cmd.extend(["-f", "json", "-o", str(output_path)])

    subprocess.run(cmd, capture_output=True, check=True)
    return parse_timing_json(timing_path)


def run_mkdssp(
    input_file: Path,
    timing_path: Path,
    output_path: Path | None = None,
) -> TimingResult | None:
    """Run mkdssp benchmark. Returns TimingResult or None on failure.

    Note: mkdssp uses 2 threads internally (fixed).
    """
    binary = get_binary_path("mkdssp")
    if not binary.exists():
        raise FileNotFoundError(f"mkdssp binary not found: {binary}")

    cmd = [
        str(binary),
        "--timing-json",
        str(timing_path),
        "--output-format",
        "json" if output_path else "dssp",
        str(input_file),
    ]
    # mkdssp uses positional argument for output file:
    # mkdssp [options] input-file [output-file]
    if output_path:
        cmd.append(str(output_path))

    subprocess.run(cmd, capture_output=True, check=True)
    return parse_timing_json_mkdssp(timing_path)


def run_benchmark(
    tool: str,
    input_file: Path,
    iterations: int = 5,
    warmup: int = 1,
    n_threads: int = 1,
    output_path: Path | None = None,
) -> BenchmarkResult:
    """Run benchmark on a single input file."""
    result = BenchmarkResult(
        file=input_file.name,
        residues=0,
        iterations=iterations,
        threads=n_threads,
    )

    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        timing_path = Path(tf.name)

    try:
        # Warmup runs
        for _ in range(warmup):
            if tool == "zig":
                run_zig(input_file, timing_path, n_threads)
            else:
                run_mkdssp(input_file, timing_path)

        # Timed runs (save output only on last iteration if requested)
        for i in range(iterations):
            save_output = output_path if (i == iterations - 1) else None
            if tool == "zig":
                timing = run_zig(input_file, timing_path, n_threads, save_output)
            else:
                timing = run_mkdssp(input_file, timing_path, save_output)

            if timing:
                result.timings.append(timing)
                if result.residues == 0:
                    result.residues = timing.residues
    finally:
        timing_path.unlink(missing_ok=True)

    return result


def print_summary(results: list[BenchmarkResult], *, title: str) -> None:
    """Print benchmark summary statistics."""
    if not results:
        return

    # Aggregate statistics
    calc_times = [r.mean_timing().calc_total_ms for r in results]
    parse_times = [r.mean_timing().parse_ms for r in results]
    total_residues = sum(r.residues for r in results)
    threads_used = sorted({r.threads for r in results})

    console.print()
    console.print(f"[bold]{title} Summary[/bold]")
    console.print(f"  Structures: {len(results):,}")
    console.print(f"  Threads: {threads_used}")
    console.print(f"  Total residues: {total_residues:,}")
    console.print()
    console.print(
        f"  Calc time (ms): mean={mean(calc_times):.2f}, "
        f"min={min(calc_times):.2f}, max={max(calc_times):.2f}"
    )
    console.print(f"  Parse time (ms): mean={mean(parse_times):.2f}")


def write_results(
    results: list[BenchmarkResult],
    output_dir: Path,
    tool: str,
    thread_counts: list[int],
    runs: int,
    pdb_ids: list[str],
    input_dir: Path,
    sample_file: Path | None,
) -> None:
    """Write benchmark results to CSV and config to JSON."""
    output_dir.mkdir(parents=True, exist_ok=True)

    # Save config
    timestamp = datetime.now().strftime("%Y-%m-%d_%H%M%S")
    config = {
        "timestamp": timestamp,
        "system": get_system_info(),
        "parameters": {
            "tool": tool,
            "thread_counts": thread_counts,
            "runs": runs,
            "structures": pdb_ids,
            "input_dir": str(input_dir),
            "sample_file": str(sample_file) if sample_file else None,
        },
    }
    config_path = output_dir / "config.json"
    config_path.write_text(json.dumps(config, indent=2))

    # Save results CSV
    csv_path = output_dir / "results.csv"
    fieldnames = [
        "file",
        "residues",
        "threads",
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

    with open(csv_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            m = r.mean_timing()
            writer.writerow(
                {
                    "file": r.file,
                    "residues": r.residues,
                    "threads": r.threads,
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

    console.print(f"\n[green]Results saved to:[/green] {output_dir}")
    console.print(f"  - {csv_path.name}")
    console.print(f"  - {config_path.name}")


@app.command()
def benchmark(
    tool: Annotated[
        str,
        typer.Option("--tool", "-t", help="Tool: zig, mkdssp"),
    ] = "zig",
    threads: Annotated[
        str,
        typer.Option(
            "--threads", "-T", help="Thread counts: '1-10' or '1,4,8' (zig only)"
        ),
    ] = "1",
    runs: Annotated[
        int,
        typer.Option("--runs", "-r", help="Number of runs per configuration"),
    ] = 5,
    warmup: Annotated[
        int,
        typer.Option("--warmup", help="Number of warmup iterations"),
    ] = 1,
    output_dir: Annotated[
        Path | None,
        typer.Option("--output-dir", "-o", help="Output directory for timing results"),
    ] = None,
    save_outputs: Annotated[
        bool,
        typer.Option(
            "--save-outputs", "-s", help="Save DSSP outputs to {output-dir}/outputs/"
        ),
    ] = False,
    input_dir: Annotated[
        Path | None,
        typer.Option("--input-dir", "-i", help="Input directory with .json.gz files"),
    ] = None,
    sample_file: Annotated[
        Path | None,
        typer.Option("--sample-file", "-S", help="Sample file from sample.py"),
    ] = None,
) -> None:
    """Run DSSP benchmark for a single tool."""
    # Validate tool
    if tool not in TOOLS:
        console.print(f"[red]Error:[/red] Unknown tool: {tool}")
        console.print(f"Available: {', '.join(TOOLS)}")
        raise typer.Exit(1)

    # Parse thread counts
    thread_counts = parse_threads(threads)

    # mkdssp uses 2 threads fixed
    if tool == "mkdssp":
        if thread_counts != [1]:
            console.print(
                "[yellow]Warning:[/yellow] mkdssp uses 2 threads internally (fixed). "
                "--threads option ignored."
            )
        thread_counts = [2]  # Fixed 2 threads for mkdssp

    # Validate binary exists
    binary = get_binary_path(tool)
    if not binary.exists():
        console.print(f"[red]Error:[/red] {tool} binary not found at {binary}")
        if tool == "zig":
            console.print("[dim]Build with: zig build -Doptimize=ReleaseFast[/dim]")
        else:
            console.print("[dim]Build with:[/dim]")
            console.print(
                "[dim]  cd benchmarks/external && "
                "git clone https://github.com/N283T/dssp-bench.git[/dim]"
            )
            console.print(
                "[dim]  cd dssp-bench && mkdir build && cd build && "
                "cmake .. && make -j[/dim]"
            )
        raise typer.Exit(1)

    # Validate sample_file requires input_dir
    if sample_file is not None and input_dir is None:
        console.print(
            "[red]Error:[/red] --sample-file requires --input-dir to be specified"
        )
        raise typer.Exit(1)

    # Load sample file if provided
    sample_ids: set[str] | None = None
    if sample_file is not None:
        if not sample_file.exists():
            console.print(f"[red]Error:[/red] Sample file not found: {sample_file}")
            raise typer.Exit(1)
        sample_ids = set(load_sample_file(sample_file))
        console.print(
            f"Loaded [cyan]{len(sample_ids):,}[/cyan] samples from {sample_file}"
        )

    # Setup input directory
    if input_dir is None:
        input_dir = Path(__file__).parent.parent / "inputs"
    if not input_dir.exists():
        console.print(f"[red]Error:[/red] Input directory not found: {input_dir}")
        raise typer.Exit(1)

    # Scan for PDB IDs
    pdb_ids = scan_input_directory(input_dir)
    if not pdb_ids:
        console.print(f"[red]Error:[/red] No .json/.json.gz files found in {input_dir}")
        raise typer.Exit(1)

    # Filter by sample file if provided
    if sample_ids is not None:
        pdb_ids = [pdb_id for pdb_id in pdb_ids if pdb_id in sample_ids]
        if not pdb_ids:
            console.print(
                "[red]Error:[/red] No matching structures found in sample file"
            )
            raise typer.Exit(1)

    console.print(f"Found [cyan]{len(pdb_ids):,}[/cyan] structures in {input_dir}")

    # Resolve input file paths
    input_files: list[Path] = []
    resolved_pdb_ids: list[str] = []
    missing_ids: list[str] = []

    for pdb_id in pdb_ids:
        file_path = get_input_file_path(input_dir, pdb_id)
        if file_path is not None:
            input_files.append(file_path)
            resolved_pdb_ids.append(pdb_id)
        else:
            missing_ids.append(pdb_id)

    if missing_ids:
        console.print(
            f"[yellow]Warning:[/yellow] {len(missing_ids)} PDB IDs not found "
            "in input directory"
        )
        if len(missing_ids) <= 10:
            console.print(f"[dim]Missing: {', '.join(missing_ids)}[/dim]")

    if not input_files:
        console.print("[red]Error:[/red] No input files found")
        raise typer.Exit(1)

    # Use resolved_pdb_ids for config (only structures actually benchmarked)
    pdb_ids = resolved_pdb_ids

    # Setup output directory
    if output_dir is None:
        output_dir = Path(__file__).parent.parent / "results" / tool

    # Setup DSSP output directory if requested
    dssp_outputs_dir: Path | None = None
    if save_outputs:
        dssp_outputs_dir = output_dir / "outputs"
        dssp_outputs_dir.mkdir(parents=True, exist_ok=True)
        console.print(f"[dim]Saving DSSP outputs to: {dssp_outputs_dir}[/dim]")
        if len(thread_counts) > 1:
            console.print(
                "[yellow]Note:[/yellow] Output saved only once "
                "(thread count does not affect DSSP results)"
            )

    # Calculate total runs
    total_runs = len(input_files) * len(thread_counts) * runs

    console.print(f"[bold]{tool.upper()}[/bold]")
    console.print(f"Files: {len(input_files)}, Threads: {thread_counts}, Runs: {runs}")
    console.print(f"Total benchmark runs: {total_runs:,}\n")

    all_results: list[BenchmarkResult] = []

    # Run benchmarks
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        BarColumn(),
        TextColumn("{task.completed}/{task.total}"),
        console=console,
    ) as progress:
        task = progress.add_task("Running", total=total_runs)

        for n_threads in thread_counts:
            for input_file in input_files:
                desc = f"{input_file.name} t={n_threads}"
                progress.update(task, description=desc)

                # Calculate output path if saving outputs (only on last thread count)
                dssp_output_path = None
                if dssp_outputs_dir and n_threads == thread_counts[-1]:
                    stem = input_file.stem
                    if stem.endswith(".json"):
                        stem = stem[:-5]  # Remove .json from .json.gz files
                    dssp_output_path = dssp_outputs_dir / f"{stem}.dssp.json"

                try:
                    result = run_benchmark(
                        tool,
                        input_file,
                        iterations=runs,
                        warmup=warmup,
                        n_threads=n_threads,
                        output_path=dssp_output_path,
                    )
                    all_results.append(result)
                except subprocess.CalledProcessError as e:
                    stderr_msg = e.stderr.decode(errors="replace") if e.stderr else ""
                    console.print(
                        f"[red]Error: {input_file.name} t={n_threads}: "
                        f"{stderr_msg}[/red]"
                    )
                except FileNotFoundError as e:
                    console.print(f"[red]Error: {e}[/red]")
                    raise typer.Exit(1) from e

                progress.advance(task, runs)

    # Print and save results
    if all_results:
        print_summary(all_results, title=tool.upper())
        write_results(
            all_results,
            output_dir,
            tool,
            thread_counts,
            runs,
            pdb_ids,
            input_dir,
            sample_file,
        )

    console.print("\n[green]Done![/green]")


if __name__ == "__main__":
    app()
