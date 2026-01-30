# External Benchmark Dependencies

Optional dependencies for running comparative benchmarks against the original mkdssp (C++).

## Setup

### mkdssp (C++ implementation)

```bash
git clone https://github.com/N283T/dssp-bench.git
cd dssp-bench
mkdir build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release
make -j
```

Binary: `dssp-bench/build/mkdssp`

## Timing Patches

The fork includes timing patches that output DSSP calculation time to stderr in a format compatible with the benchmark runner:

```
TIMING: residues=N parse_ms=X.XXX calc_total_ms=X.XXX
```

This allows fair DSSP-only timing comparison (excluding file I/O where possible).

## Running Benchmarks

After building the dependency:

```bash
cd /path/to/dssp-zig/benchmarks
python scripts/run.py inputs/*.json.gz --compare-mkdssp
```

The benchmark script automatically detects the binary in this directory.
