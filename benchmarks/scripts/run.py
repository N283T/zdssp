#!/usr/bin/env python3
"""Run DSSP benchmarks on JSON input files.

Measures pure calculation time by parsing timing output from dssp_zig --timing.

Usage:
    python run.py inputs/*.json.gz
    python run.py inputs/*.json.gz --iterations 10 --output results/bench.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from statistics import mean, stdev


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


TIMING_PATTERN = re.compile(
    r"TIMING: "
    r"residues=(\d+) "
    r"parse_ms=([\d.]+) "
    r"chain_breaks_ms=([\d.]+) "
    r"hydrogen_ms=([\d.]+) "
    r"geometry_ms=([\d.]+) "
    r"near_pairs_ms=([\d.]+) "
    r"hbond_ms=([\d.]+) "
    r"beta_sheet_ms=([\d.]+) "
    r"helix_ms=([\d.]+) "
    r"pp_helix_ms=([\d.]+) "
    r"accessibility_ms=([\d.]+) "
    r"calc_total_ms=([\d.]+)"
)


def parse_timing(stderr: str) -> TimingResult | None:
    """Parse timing output from dssp_zig --timing."""
    match = TIMING_PATTERN.search(stderr)
    if not match:
        return None
    return TimingResult(
        residues=int(match.group(1)),
        parse_ms=float(match.group(2)),
        chain_breaks_ms=float(match.group(3)),
        hydrogen_ms=float(match.group(4)),
        geometry_ms=float(match.group(5)),
        near_pairs_ms=float(match.group(6)),
        hbond_ms=float(match.group(7)),
        beta_sheet_ms=float(match.group(8)),
        helix_ms=float(match.group(9)),
        pp_helix_ms=float(match.group(10)),
        accessibility_ms=float(match.group(11)),
        calc_total_ms=float(match.group(12)),
    )


def run_benchmark(
    dssp_path: Path,
    input_file: Path,
    iterations: int = 5,
    warmup: int = 1,
) -> BenchmarkResult:
    """Run benchmark on a single input file."""
    result = BenchmarkResult(
        file=input_file.name,
        residues=0,
        iterations=iterations,
    )

    # Warmup runs
    for _ in range(warmup):
        subprocess.run(
            [str(dssp_path), str(input_file), "--timing"],
            capture_output=True,
            check=True,
        )

    # Timed runs
    for _ in range(iterations):
        proc = subprocess.run(
            [str(dssp_path), str(input_file), "--timing"],
            capture_output=True,
            check=True,
        )
        timing = parse_timing(proc.stderr.decode())
        if timing:
            result.timings.append(timing)
            if result.residues == 0:
                result.residues = timing.residues

    return result


def print_results(results: list[BenchmarkResult]) -> None:
    """Print benchmark results in a formatted table."""
    print()
    print("=" * 80)
    print("  DSSP-Zig Benchmark Results")
    print("=" * 80)
    print()
    print(
        f"{'File':<25} {'Residues':>8} {'Calc(ms)':>10} {'StdDev':>8} "
        f"{'Parse':>8} {'Access':>8} {'Other':>8}"
    )
    print("-" * 80)

    for r in results:
        m = r.mean_timing()
        other_ms = m.calc_total_ms - m.accessibility_ms
        print(
            f"{r.file:<25} {r.residues:>8} {m.calc_total_ms:>10.2f} "
            f"{r.stdev_calc_total():>8.2f} {m.parse_ms:>8.2f} "
            f"{m.accessibility_ms:>8.2f} {other_ms:>8.2f}"
        )

    print("-" * 80)
    print()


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

    print(f"Results written to {output_path}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run DSSP benchmarks")
    parser.add_argument("inputs", nargs="+", type=Path, help="Input JSON files")
    parser.add_argument(
        "--dssp",
        type=Path,
        default=Path("zig-out/bin/dssp_zig"),
        help="Path to dssp_zig binary (default: zig-out/bin/dssp_zig)",
    )
    parser.add_argument(
        "-n",
        "--iterations",
        type=int,
        default=5,
        help="Number of iterations per file (default: 5)",
    )
    parser.add_argument(
        "--warmup",
        type=int,
        default=1,
        help="Number of warmup iterations (default: 1)",
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        help="Output CSV file for results",
    )

    args = parser.parse_args()

    # Resolve dssp path relative to project root
    dssp_path = args.dssp
    if not dssp_path.is_absolute():
        # Try relative to script location first
        script_dir = Path(__file__).parent.parent.parent
        candidate = script_dir / dssp_path
        if candidate.exists():
            dssp_path = candidate

    if not dssp_path.exists():
        print(f"Error: dssp_zig not found at {dssp_path}", file=sys.stderr)
        print("Build with: zig build", file=sys.stderr)
        return 1

    results = []
    for input_file in args.inputs:
        if not input_file.exists():
            print(f"Warning: {input_file} does not exist, skipping", file=sys.stderr)
            continue

        print(f"Benchmarking {input_file.name}...", end=" ", flush=True)
        try:
            result = run_benchmark(
                dssp_path,
                input_file,
                iterations=args.iterations,
                warmup=args.warmup,
            )
            results.append(result)
            print(f"{result.residues} residues, {result.mean_timing().calc_total_ms:.2f}ms")
        except subprocess.CalledProcessError as e:
            print(f"Error: {e}", file=sys.stderr)
            continue

    if results:
        print_results(results)
        if args.output:
            write_csv(results, args.output)

    return 0


if __name__ == "__main__":
    sys.exit(main())
