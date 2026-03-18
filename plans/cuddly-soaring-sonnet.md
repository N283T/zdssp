# Plan: Remove detailed results table from run.py

## Goal
Remove the full results table at the end of `benchmarks/scripts/run.py` and replace with a summary only.

## Problem
The current `print_results_table` function prints every benchmark result row, which is too long to read when running many files.

## Changes

### 1. Replace `print_results_table` with `print_summary`

**File:** `benchmarks/scripts/run.py`

**Current behavior (lines 372-394):**
- Prints a table with one row per file/thread combination
- Shows: File, Residues, Threads, Calc(ms), StdDev, Parse

**New behavior:**
- Print aggregate summary statistics only
- Show:
  - Total structures processed
  - Thread counts tested
  - Total residues processed
  - Calc time: mean, min, max
  - Parse time: mean
  - Results saved location

### 2. Implementation

Replace `print_results_table` function with:

```python
def print_summary(results: list[BenchmarkResult], *, title: str) -> None:
    """Print benchmark summary statistics."""
    if not results:
        return

    # Aggregate statistics
    calc_times = [r.mean_timing().calc_total_ms for r in results]
    parse_times = [r.mean_timing().parse_ms for r in results]
    total_residues = sum(r.residues for r in results)
    threads_used = sorted(set(r.threads for r in results))

    console.print()
    console.print(f"[bold]{title} Summary[/bold]")
    console.print(f"  Structures: {len(results):,}")
    console.print(f"  Threads: {threads_used}")
    console.print(f"  Total residues: {total_residues:,}")
    console.print()
    console.print(f"  Calc time (ms): mean={mean(calc_times):.2f}, min={min(calc_times):.2f}, max={max(calc_times):.2f}")
    console.print(f"  Parse time (ms): mean={mean(parse_times):.2f}")
```

### 3. Update call site

**Line 697:** Change `print_results_table` to `print_summary`

## Files Modified
- `benchmarks/scripts/run.py`

## Verification
1. Run benchmark with a few files:
   ```bash
   ./benchmarks/scripts/run.py --tool zig --threads 1 --runs 1 \
       --input-dir benchmarks/inputs/ \
       --sample-file benchmarks/samples/stratified_1k.json
   ```
2. Verify summary is shown instead of full table
3. Verify CSV still contains full results
