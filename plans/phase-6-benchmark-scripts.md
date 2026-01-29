# Phase 6: Benchmark Scripts

## Goal

Create organized benchmark scripts to measure and track performance.

## Tasks

- [ ] Create benchmarks directory structure
  ```
  benchmarks/
  ├── README.md
  ├── run_benchmarks.py
  ├── datasets/
  │   └── .gitkeep
  └── results/
      └── .gitkeep
  ```
- [ ] Implement benchmark runner script
  - Accept dataset directory as input
  - Run dssp_zig with various configurations
  - Measure wall time, CPU time, memory usage
  - Output results in JSON format
- [ ] Create benchmark configurations
  - Single-threaded baseline
  - Multi-threaded (file parallelism)
  - Multi-threaded (residue parallelism)
  - Various thread counts (1, 2, 4, 8, auto)
- [ ] Add dataset download script
  - Download PDB structures from RCSB
  - Support different dataset sizes (small, medium, large)
  - Cache downloaded files
- [ ] Create comparison benchmarks
  - Compare with original DSSP (if available)
  - Compare with BioPython DSSP wrapper
  - Compare Zig vs Python wrapper overhead
- [ ] Add visualization
  - Generate performance charts
  - Throughput vs thread count
  - Scaling efficiency
- [ ] Document benchmark methodology
  - Hardware requirements
  - How to run benchmarks
  - How to interpret results

## Benchmark Script Structure

```python
#!/usr/bin/env python3
"""Benchmark runner for dssp-zig."""

import argparse
import json
import subprocess
import time
from pathlib import Path

def run_benchmark(
    dataset_dir: Path,
    n_threads: int,
    parallelism: str,
    repeat: int = 3,
) -> dict:
    """Run benchmark with given configuration."""
    times = []
    for _ in range(repeat):
        start = time.perf_counter()
        subprocess.run([
            "dssp_zig",
            str(dataset_dir),
            "--output-dir", "/tmp/bench_output",
            "--n-threads", str(n_threads),
            "--parallelism", parallelism,
            "--quiet",
        ], check=True)
        times.append(time.perf_counter() - start)

    return {
        "n_threads": n_threads,
        "parallelism": parallelism,
        "times": times,
        "mean": sum(times) / len(times),
        "min": min(times),
        "max": max(times),
    }
```

## Notes

- Use hyperfine for CLI benchmarking if available
- Include cold start vs warm cache measurements
- Document system specifications in results

---
- [ ] **DONE** - Phase complete
