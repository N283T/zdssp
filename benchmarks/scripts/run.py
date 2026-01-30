#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# ///
"""Run DSSP benchmarks on JSON input files.

Measures pure calculation time by parsing timing output from dssp_zig --timing.

Usage:
    ./run.py inputs/*.json.gz
    ./run.py inputs/*.json.gz --iterations 10 --output results/bench.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import subprocess
import sys
from dataclasses import dataclass, field
from math import exp, fsum, log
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


# dssp_zig outputs detailed per-step timing
TIMING_PATTERN_ZIG = re.compile(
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

# mkdssp outputs simpler timing (no per-step breakdown)
TIMING_PATTERN_MKDSSP = re.compile(
    r"TIMING: "
    r"residues=(\d+) "
    r"parse_ms=([\d.]+) "
    r"calc_total_ms=([\d.]+)"
)


def parse_timing_zig(stderr: str) -> TimingResult | None:
    """Parse timing output from dssp_zig --timing."""
    match = TIMING_PATTERN_ZIG.search(stderr)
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


def parse_timing_mkdssp(stderr: str) -> TimingResult | None:
    """Parse timing output from mkdssp --timing."""
    match = TIMING_PATTERN_MKDSSP.search(stderr)
    if not match:
        return None
    return TimingResult(
        residues=int(match.group(1)),
        parse_ms=float(match.group(2)),
        calc_total_ms=float(match.group(3)),
    )


def parse_timing(stderr: str, *, is_mkdssp: bool = False) -> TimingResult | None:
    """Parse timing output from either dssp_zig or mkdssp."""
    if is_mkdssp:
        return parse_timing_mkdssp(stderr)
    return parse_timing_zig(stderr)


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

    # Build command - mkdssp uses --output-format dssp instead of positional output
    if is_mkdssp:
        cmd = [str(dssp_path), "--timing", "--output-format", "dssp", str(input_file)]
    else:
        cmd = [str(dssp_path), str(input_file), "--timing"]

    # Warmup runs
    for _ in range(warmup):
        subprocess.run(
            cmd,
            capture_output=True,
            check=True,
        )

    # Timed runs
    for _ in range(iterations):
        proc = subprocess.run(
            cmd,
            capture_output=True,
            check=True,
        )
        timing = parse_timing(proc.stderr.decode(errors="replace"), is_mkdssp=is_mkdssp)
        if timing:
            result.timings.append(timing)
            if result.residues == 0:
                result.residues = timing.residues

    return result


def print_results(results: list[BenchmarkResult], *, title: str = "DSSP-Zig") -> None:
    """Print benchmark results in a formatted table."""
    print()
    print("=" * 80)
    print(f"  {title} Benchmark Results")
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


def print_comparison(
    zig_results: list[BenchmarkResult], mkdssp_results: list[BenchmarkResult]
) -> None:
    """Print comparison between dssp_zig and mkdssp."""
    print()
    print("=" * 80)
    print("  Comparison: dssp_zig vs mkdssp (C++)")
    print("=" * 80)
    print()
    print(
        f"{'File':<25} {'Residues':>8} {'Zig(ms)':>10} {'C++(ms)':>10} {'Speedup':>10}"
    )
    print("-" * 80)

    # Create lookup by file name
    mkdssp_by_file = {r.file: r for r in mkdssp_results}

    speedups: list[float] = []
    total_zig_ms = 0.0
    total_mkdssp_ms = 0.0

    for zig in zig_results:
        mkdssp = mkdssp_by_file.get(zig.file)
        if not mkdssp:
            print(
                f"Warning: No mkdssp result for {zig.file}, skipping",
                file=sys.stderr,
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

        print(
            f"{zig.file:<25} {zig.residues:>8} {zig_ms:>10.2f} "
            f"{mkdssp_ms:>10.2f} {speedup_str:>10}"
        )

    print("-" * 80)

    # Print summary
    if speedups:
        # Geometric mean is appropriate for speedup ratios
        geometric_mean = exp(fsum(log(s) for s in speedups) / len(speedups))
        overall_speedup = total_mkdssp_ms / total_zig_ms if total_zig_ms > 0 else 0.0
        print(
            f"{'Average':<25} {'-':>8} {total_zig_ms:>10.2f} "
            f"{total_mkdssp_ms:>10.2f} {overall_speedup:>9.2f}x"
        )
        print(f"  (geometric mean speedup: {geometric_mean:.2f}x)")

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

    print(f"Comparison results written to {output_path}")


def find_mkdssp_binary() -> Path | None:
    """Find mkdssp binary in external directory."""
    script_dir = Path(__file__).parent.parent
    candidates = [
        script_dir / "external" / "dssp-bench" / "build" / "mkdssp",
        script_dir / "external" / "dssp-bench" / "mkdssp",
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return None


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
    parser.add_argument(
        "--compare-mkdssp",
        action="store_true",
        help="Also run mkdssp (C++) for comparison",
    )
    parser.add_argument(
        "--mkdssp",
        type=Path,
        help="Path to mkdssp binary (default: external/dssp-bench/build/mkdssp)",
    )
    parser.add_argument(
        "--output-comparison",
        type=Path,
        help="Output CSV file for comparison results (requires --compare-mkdssp)",
    )

    args = parser.parse_args()

    # Validate argument combinations
    if args.output_comparison and not args.compare_mkdssp:
        print(
            "Error: --output-comparison requires --compare-mkdssp",
            file=sys.stderr,
        )
        return 1

    # Resolve dssp_zig path relative to project root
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

    # Find mkdssp if comparison requested
    mkdssp_path = None
    if args.compare_mkdssp:
        mkdssp_path = args.mkdssp or find_mkdssp_binary()
        if not mkdssp_path or not mkdssp_path.exists():
            print(
                "Warning: mkdssp not found. Build with:",
                file=sys.stderr,
            )
            print(
                "  cd benchmarks/external && git clone https://github.com/N283T/dssp-bench.git",
                file=sys.stderr,
            )
            print(
                "  cd dssp-bench && mkdir build && cd build && cmake .. && make -j",
                file=sys.stderr,
            )
            mkdssp_path = None

    zig_results = []
    mkdssp_results = []

    for input_file in args.inputs:
        if not input_file.exists():
            print(f"Warning: {input_file} does not exist, skipping", file=sys.stderr)
            continue

        # Run dssp_zig
        print(f"Benchmarking {input_file.name} (zig)...", end=" ", flush=True)
        try:
            result = run_benchmark(
                dssp_path,
                input_file,
                iterations=args.iterations,
                warmup=args.warmup,
            )
            zig_results.append(result)
            calc_ms = result.mean_timing().calc_total_ms
            print(f"{result.residues} residues, {calc_ms:.2f}ms")
        except subprocess.CalledProcessError as e:
            stderr_msg = e.stderr.decode(errors="replace") if e.stderr else ""
            print(f"Error: {e}\n{stderr_msg}", file=sys.stderr)
            continue

        # Run mkdssp if comparison requested
        if mkdssp_path:
            print(f"Benchmarking {input_file.name} (C++)...", end=" ", flush=True)
            try:
                result = run_benchmark(
                    mkdssp_path,
                    input_file,
                    iterations=args.iterations,
                    warmup=args.warmup,
                    is_mkdssp=True,
                )
                mkdssp_results.append(result)
                print(
                    f"{result.residues} residues, "
                    f"{result.mean_timing().calc_total_ms:.2f}ms"
                )
            except subprocess.CalledProcessError as e:
                stderr_msg = e.stderr.decode(errors="replace") if e.stderr else ""
                print(f"Error: {e}\n{stderr_msg}", file=sys.stderr)
                continue

    if zig_results:
        print_results(zig_results, title="DSSP-Zig")
        if args.output:
            write_csv(zig_results, args.output)

    if mkdssp_results:
        print_results(mkdssp_results, title="mkdssp (C++)")

    if zig_results and mkdssp_results:
        print_comparison(zig_results, mkdssp_results)
        if args.output_comparison:
            write_comparison_csv(zig_results, mkdssp_results, args.output_comparison)

    return 0


if __name__ == "__main__":
    sys.exit(main())
