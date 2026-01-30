#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.10"
# dependencies = ["polars", "rich", "typer"]
# ///
"""Analyze and compare DSSP benchmark results.

Usage:
    # Summary statistics
    ./analyze.py summary

    # Compare zig vs mkdssp
    ./analyze.py compare

    # Export comparison CSV
    ./analyze.py export
"""

from __future__ import annotations

import csv
from math import exp, fsum, log
from pathlib import Path

import polars as pl
import typer
from rich import print as rprint
from rich.table import Table

app = typer.Typer(help=__doc__)

RESULTS_DIR = Path(__file__).parent.parent / "results"


def load_data() -> pl.DataFrame:
    """Load all benchmark results into a single DataFrame."""
    csv_files = list(RESULTS_DIR.glob("*/results.csv"))
    if not csv_files:
        raise FileNotFoundError(f"No results.csv files found in {RESULTS_DIR}")

    dfs = []
    for f in csv_files:
        tool = f.parent.name
        df = pl.read_csv(f).with_columns(pl.lit(tool).alias("tool"))
        dfs.append(df)

    return pl.concat(dfs).sort(["tool", "residues"])


@app.command()
def summary():
    """Print summary statistics for each tool."""
    df = load_data()

    table = Table(title="DSSP Benchmark Summary")
    table.add_column("Tool", style="cyan")
    table.add_column("Threads", justify="right")
    table.add_column("Files", justify="right")
    table.add_column("Median(ms)", justify="right")
    table.add_column("Mean(ms)", justify="right")
    table.add_column("P95(ms)", justify="right")

    stats = (
        df.group_by(["tool", "threads"])
        .agg(
            pl.len().alias("n"),
            pl.col("calc_total_ms").cast(pl.Float64).median().alias("median"),
            pl.col("calc_total_ms").cast(pl.Float64).mean().alias("mean"),
            pl.col("calc_total_ms").cast(pl.Float64).quantile(0.95).alias("p95"),
        )
        .sort(["tool", "threads"])
    )

    for row in stats.iter_rows(named=True):
        table.add_row(
            row["tool"],
            str(row["threads"]),
            f"{row['n']:,}",
            f"{row['median']:.2f}",
            f"{row['mean']:.2f}",
            f"{row['p95']:.2f}",
        )

    rprint(table)
    rprint(f"\n[dim]Results loaded from: {RESULTS_DIR}[/dim]")


@app.command()
def compare():
    """Compare zig vs mkdssp performance."""
    df = load_data()

    # Check available tools
    tools = df["tool"].unique().to_list()
    if "zig" not in tools:
        rprint("[red]Error:[/red] No zig results found")
        raise typer.Exit(1)
    if "mkdssp" not in tools:
        rprint("[red]Error:[/red] No mkdssp results found")
        raise typer.Exit(1)

    # Pivot to get zig and mkdssp side by side
    # Note: mkdssp is always 2 threads, zig may have multiple thread configs
    df_zig = df.filter(pl.col("tool") == "zig")
    df_mkdssp = df.filter(pl.col("tool") == "mkdssp")

    # Get unique thread counts for zig
    zig_threads = sorted(df_zig["threads"].unique().to_list())

    for n_threads in zig_threads:
        df_zig_t = df_zig.filter(pl.col("threads") == n_threads)

        # Join on file name
        comparison = df_zig_t.select(
            pl.col("file"),
            pl.col("residues"),
            pl.col("calc_total_ms").cast(pl.Float64).alias("zig_ms"),
        ).join(
            df_mkdssp.select(
                pl.col("file"),
                pl.col("calc_total_ms").cast(pl.Float64).alias("mkdssp_ms"),
            ),
            on="file",
            how="inner",
        )

        if comparison.height == 0:
            continue

        # Calculate speedup (mkdssp_ms / zig_ms)
        comparison = comparison.with_columns(
            (pl.col("mkdssp_ms") / pl.col("zig_ms")).alias("speedup")
        )

        # Print table
        table = Table(title=f"Comparison: Zig (t={n_threads}) vs mkdssp (t=2)")
        table.add_column("File", style="cyan")
        table.add_column("Residues", justify="right")
        table.add_column("Zig(ms)", justify="right")
        table.add_column("mkdssp(ms)", justify="right")
        table.add_column("Speedup", justify="right", style="green")

        for row in comparison.sort("residues").iter_rows(named=True):
            speedup_str = f"{row['speedup']:.2f}x"
            if row["speedup"] < 1.0:
                speedup_str = f"[red]{speedup_str}[/red]"
            else:
                speedup_str = f"[green]{speedup_str}[/green]"

            table.add_row(
                row["file"],
                str(row["residues"]),
                f"{row['zig_ms']:.2f}",
                f"{row['mkdssp_ms']:.2f}",
                speedup_str,
            )

        rprint()
        rprint(table)

        # Summary stats
        speedups = comparison["speedup"].to_list()
        total_zig = comparison["zig_ms"].sum()
        total_mkdssp = comparison["mkdssp_ms"].sum()

        if speedups:
            # Geometric mean for ratios
            geometric_mean = exp(fsum(log(s) for s in speedups) / len(speedups))
            overall = total_mkdssp / total_zig if total_zig > 0 else 0.0

            rprint()
            rprint(
                f"[bold]Overall:[/bold] {total_zig:.2f}ms (Zig) vs "
                f"{total_mkdssp:.2f}ms (mkdssp) = "
                f"[green]{overall:.2f}x[/green] speedup"
            )
            rprint(f"[dim]Geometric mean speedup: {geometric_mean:.2f}x[/dim]")


@app.command()
def export(
    output: Path | None = None,
):
    """Export comparison results to CSV.

    Output defaults to results/comparison.csv
    """
    df = load_data()

    tools = df["tool"].unique().to_list()
    if "zig" not in tools or "mkdssp" not in tools:
        rprint("[red]Error:[/red] Need both zig and mkdssp results")
        raise typer.Exit(1)

    df_zig = df.filter(pl.col("tool") == "zig")
    df_mkdssp = df.filter(pl.col("tool") == "mkdssp")

    zig_threads = sorted(df_zig["threads"].unique().to_list())

    if output is None:
        output = RESULTS_DIR / "comparison.csv"

    output.parent.mkdir(parents=True, exist_ok=True)

    fieldnames = [
        "file",
        "residues",
        "zig_threads",
        "zig_calc_ms",
        "zig_stdev_ms",
        "mkdssp_calc_ms",
        "mkdssp_stdev_ms",
        "speedup",
    ]

    with open(output, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()

        for n_threads in zig_threads:
            df_zig_t = df_zig.filter(pl.col("threads") == n_threads)

            comparison = df_zig_t.select(
                pl.col("file"),
                pl.col("residues"),
                pl.col("calc_total_ms").cast(pl.Float64).alias("zig_ms"),
                pl.col("calc_stdev_ms").cast(pl.Float64).alias("zig_stdev"),
            ).join(
                df_mkdssp.select(
                    pl.col("file"),
                    pl.col("calc_total_ms").cast(pl.Float64).alias("mkdssp_ms"),
                    pl.col("calc_stdev_ms").cast(pl.Float64).alias("mkdssp_stdev"),
                ),
                on="file",
                how="inner",
            )

            for row in comparison.sort("residues").iter_rows(named=True):
                speedup = row["mkdssp_ms"] / row["zig_ms"] if row["zig_ms"] > 0 else 0.0
                writer.writerow(
                    {
                        "file": row["file"],
                        "residues": row["residues"],
                        "zig_threads": n_threads,
                        "zig_calc_ms": f"{row['zig_ms']:.3f}",
                        "zig_stdev_ms": f"{row['zig_stdev']:.3f}",
                        "mkdssp_calc_ms": f"{row['mkdssp_ms']:.3f}",
                        "mkdssp_stdev_ms": f"{row['mkdssp_stdev']:.3f}",
                        "speedup": f"{speedup:.3f}",
                    }
                )

    rprint(f"[green]Comparison saved to:[/green] {output}")


@app.command()
def threads():
    """Show thread scaling for zig."""
    df = load_data()

    df_zig = df.filter(pl.col("tool") == "zig")
    zig_threads = sorted(df_zig["threads"].unique().to_list())

    if len(zig_threads) <= 1:
        rprint(
            "[yellow]Only one thread count. Run with --threads to see scaling.[/yellow]"
        )
        return

    # Get unique files
    files = df_zig["file"].unique().to_list()

    table = Table(title="Zig Thread Scaling")
    table.add_column("File", style="cyan")
    table.add_column("Residues", justify="right")

    for t in zig_threads:
        table.add_column(f"t={t}(ms)", justify="right")

    table.add_column("Speedup", justify="right", style="green")

    for file in sorted(files):
        df_file = df_zig.filter(pl.col("file") == file).sort("threads")
        residues = df_file["residues"][0]

        times = []
        for t in zig_threads:
            df_t = df_file.filter(pl.col("threads") == t)
            if df_t.height > 0:
                time_ms = float(df_t["calc_total_ms"][0])
                times.append(f"{time_ms:.2f}")
            else:
                times.append("-")

        # Calculate speedup (t=1 vs max threads)
        t1_df = df_file.filter(pl.col("threads") == 1)
        t_max_df = df_file.filter(pl.col("threads") == max(zig_threads))

        if t1_df.height > 0 and t_max_df.height > 0:
            t1 = float(t1_df["calc_total_ms"][0])
            t_max = float(t_max_df["calc_total_ms"][0])
            speedup = t1 / t_max if t_max > 0 else 0.0
            speedup_str = f"{speedup:.2f}x"
        else:
            speedup_str = "-"

        table.add_row(file, str(residues), *times, speedup_str)

    rprint()
    rprint(table)
    rprint(f"\n[dim]Speedup = t=1 / t={max(zig_threads)}[/dim]")


if __name__ == "__main__":
    app()
