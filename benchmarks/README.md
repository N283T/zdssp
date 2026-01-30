# DSSP-Zig Benchmarks

Benchmark infrastructure for measuring DSSP calculation performance.

## Overview

This benchmark suite measures pure DSSP calculation time by:
1. Pre-generating minimal JSON files from PDB/mmCIF structures
2. Running dssp_zig with `--timing` to measure calculation only
3. Parsing timing output for statistical analysis

## Setup

### Prerequisites

```bash
# Create Python virtual environment
cd benchmarks
uv venv
source .venv/bin/activate
uv pip install -e .
```

### Generate Input Files

Download protein structures and convert to JSON:

```bash
# Download example structures
curl -O https://files.rcsb.org/download/1CRN.cif
curl -O https://files.rcsb.org/download/1AKE.cif

# Convert to benchmark JSON format
python scripts/generate_json.py *.cif -o inputs/ -v

# Clean up source files
rm *.cif
```

## Running Benchmarks

### Basic Usage

```bash
# Run benchmark on all inputs
python scripts/run.py inputs/*.json.gz

# With more iterations
python scripts/run.py inputs/*.json.gz -n 20

# Export to CSV
python scripts/run.py inputs/*.json.gz -o results/benchmark.csv
```

### Compare with mkdssp (C++)

Set up the reference implementation:

```bash
cd external
git clone https://github.com/N283T/dssp-bench.git
cd dssp-bench
mkdir build && cd build
cmake .. -DCMAKE_BUILD_TYPE=Release
make -j
```

Run comparison:

```bash
python scripts/run.py inputs/*.json.gz --compare-mkdssp
```

## File Structure

```
benchmarks/
├── inputs/           # Pre-generated JSON input files
├── results/          # Benchmark output (CSV, JSON)
├── scripts/
│   ├── generate_json.py   # PDB/mmCIF to JSON converter
│   └── run.py             # Benchmark runner
├── external/         # Reference implementations
│   └── dssp-bench/   # Forked mkdssp with timing
└── pyproject.toml    # Python dependencies
```

## JSON Format

The benchmark JSON format contains minimal data for DSSP calculation:

```json
{
  "residues": [
    {
      "chain_id": "A",
      "seq_id": 1,
      "compound_id": "THR",
      "atoms": {
        "N": [17.047, 14.099, 3.625],
        "CA": [16.967, 12.784, 4.338],
        "C": [15.685, 12.755, 5.133],
        "O": [15.268, 13.825, 5.594]
      },
      "side_chain": [
        {"name": "CB", "pos": [18.17, 12.703, 5.337]}
      ]
    }
  ],
  "ss_bonds": [
    {"chain1": "A", "seq1": 3, "chain2": "A", "seq2": 40}
  ]
}
```

## Timing Output Format

Both dssp_zig and mkdssp output timing to stderr:

```
TIMING: residues=N parse_ms=X.XXX calc_total_ms=X.XXX ...
```

The benchmark runner parses this format for analysis.
