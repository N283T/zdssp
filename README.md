# dssp-zig

A high-performance Zig implementation of DSSP (Dictionary of Secondary Structure of Proteins), ported from the C++20 [libdssp](https://github.com/PDB-REDO/dssp) library.

## Features

- **Secondary structure assignment**: H (alpha helix), B (beta bridge), E (strand), G (3-10 helix), I (pi helix), P (PP-II helix), T (turn), S (bend)
- **Surface accessibility calculation**: Fibonacci sphere method with 200 test points
- **Multiple input formats**: mmCIF, PDB, JSON (supports gzip compression: `.pdb.gz`, `.cif.gz`)
- **Output formats**: JSON, legacy DSSP format
- **Batch processing**: Process entire directories with file-level or residue-level parallelism
- **Python bindings**: Use dssp-zig from Python with a simple API
- **Multi-threaded**: Configurable thread count for accessibility calculation
- **Performance**: 2-3x faster than C++ DSSP on DSSP-only calculation

## Installation

Requires Zig 0.14.0 or later.

```bash
git clone https://github.com/your-username/dssp-zig.git
cd dssp-zig
zig build -Doptimize=ReleaseFast
```

## Usage

```bash
# Basic usage (mmCIF input, JSON output)
./zig-out/bin/dssp_zig structure.cif

# PDB input with legacy output format
./zig-out/bin/dssp_zig structure.pdb -f legacy

# Specify output file
./zig-out/bin/dssp_zig structure.cif -o result.json

# Control thread count (0 = auto, 1 = single-threaded)
./zig-out/bin/dssp_zig structure.cif --n-threads=4

# Show timing breakdown
./zig-out/bin/dssp_zig structure.cif --timing

# Skip accessibility calculation (faster)
./zig-out/bin/dssp_zig structure.cif --no-accessibility

# Gzip compressed files are automatically decompressed
./zig-out/bin/dssp_zig structure.cif.gz
./zig-out/bin/dssp_zig structure.pdb.gz
```

### Options

| Option | Description |
|--------|-------------|
| `-i, --input FILE` | Input structure file |
| `-o, --output FILE` | Output file (default: stdout) |
| `-f, --format FORMAT` | Output format: `json` or `legacy` (default: json) |
| `--input-format FMT` | Input format: `json`, `cif`, `mmcif`, or `pdb` (auto-detected) |
| `--model N` | Model number to process (default: 1) |
| `--no-accessibility` | Skip surface accessibility calculation |
| `--pp-stretch N` | PP-II helix stretch length: 2 or 3 (default: 3) |
| `--n-threads N` | Number of threads (default: auto-detect) |
| `--timing` | Show timing breakdown |
| `-h, --help` | Show help |

### Batch Processing

Process all structure files in a directory:

```bash
# Process all files in a directory
./zig-out/bin/dssp_zig input_dir/ --output-dir output_dir/

# Process only mmCIF files
./zig-out/bin/dssp_zig input_dir/ --output-dir output_dir/ --input-format cif

# Recursively process subdirectories
./zig-out/bin/dssp_zig input_dir/ --output-dir output_dir/ --recursive

# Use file-level parallelism (default, best for many small files)
./zig-out/bin/dssp_zig input_dir/ --output-dir output_dir/ --parallelism file

# Use residue-level parallelism (best for few large files)
./zig-out/bin/dssp_zig input_dir/ --output-dir output_dir/ --parallelism residue

# Quiet mode (suppress progress output)
./zig-out/bin/dssp_zig input_dir/ --output-dir output_dir/ --quiet
```

Batch-specific options:

| Option | Description |
|--------|-------------|
| `--output-dir DIR` | Output directory (enables batch mode) |
| `--parallelism MODE` | `file` (parallel files) or `residue` (parallel residues) |
| `-r, --recursive` | Recursively scan subdirectories |
| `-q, --quiet` | Suppress progress output |

## Python Bindings

Install the Python package:

```bash
cd python
pip install -e .
```

### Single File

```python
from dssp_zig import calculate_from_file, calculate

# From file path
result = calculate_from_file("structure.cif")
print(result.get_sequence())           # One-letter sequence
print(result.get_secondary_structure()) # H, E, T, S, G, I, B, or space

# From string/bytes
with open("structure.pdb") as f:
    result = calculate(f.read(), format="pdb")

# Access residue details
for residue in result.residues:
    print(f"{residue.chain_id}:{residue.seq_id} {residue.secondary_structure}")
```

### Batch Processing

```python
from dssp_zig import calculate_batch

# Process directory
result = calculate_batch("input_dir/", input_format="cif")

print(f"Processed {result.successful}/{result.total_files} files")
print(f"Throughput: {result.throughput:.1f} files/sec")

# Access individual results
for filename, dssp_result in result.results.items():
    print(f"{filename}: {len(dssp_result.residues)} residues")
```

### Options

All functions accept these optional parameters:

| Parameter | Description |
|-----------|-------------|
| `model` | Model number to process (default: 1) |
| `no_accessibility` | Skip accessibility calculation |
| `pp_stretch` | PP-II helix stretch length (2 or 3) |
| `n_threads` | Number of threads (0=auto, 1=single) |
| `executable` | Path to dssp_zig binary |

Additional parameters for `calculate_batch()`:

| Parameter | Description |
|-----------|-------------|
| `input_format` | Filter by format: `'auto'`, `'pdb'`, `'cif'`, `'mmcif'` |
| `output_dir` | Directory to save output files |
| `parallelism` | Strategy: `'file'` or `'residue'` |
| `recursive` | Recursively scan subdirectories |
| `quiet` | Suppress progress output |

## Performance

Benchmarks comparing dssp-zig vs C++ mkdssp (DSSP-only calculation time):

| Protein | Residues | C++ DSSP | Zig DSSP | Speedup |
|---------|----------|----------|----------|---------|
| 1CRN | 46 | 2.3ms | 2.2ms | 1.05x |
| 1HHO | 574 | 16.5ms | 7.4ms | 2.2x |
| 4HHB | 574 | 34.5ms | 13.7ms | 2.5x |
| 1AON | 4872 | 583.1ms | 176.2ms | 3.3x |

See [docs/PERFORMANCE.md](docs/PERFORMANCE.md) for detailed performance analysis.

## Compatibility with mkdssp

dssp-zig produces results that are **99.99%+ identical** to the reference C++ implementation (mkdssp). In extensive testing across ~5 million residues, only 8 residues showed differences (0.00015%).

### Known Differences

| Category | Cause | Impact |
|----------|-------|--------|
| H-bond threshold | Floating-point precision at -0.5 kcal/mol boundary | H↔T, E↔B differences |
| Bridge sorting | dssp-zig uses deterministic tiebreakers (see below) | E↔B in rare edge cases |

### Deterministic Bridge Sorting (dssp-zig improvement)

mkdssp's bridge comparison uses only `(chain, iBegin)` with **no tiebreaker** for equal keys, making results dependent on the sort algorithm's behavior with equal elements.

dssp-zig adds deterministic tiebreakers for reproducible results:

```
Sort order: chain → iBegin → size (descending) → jBegin
```

**Design rationale:**
- Larger bridges are processed first → more likely to form extended ladders
- Results are always deterministic, regardless of sort algorithm implementation
- mkdssp's results can vary between compilers/platforms; dssp-zig's are consistent

See [docs/MKDSSP_COMPATIBILITY.md](docs/MKDSSP_COMPATIBILITY.md) for detailed technical analysis.

## Documentation

- [MKDSSP_COMPATIBILITY.md](docs/MKDSSP_COMPATIBILITY.md) - Detailed mkdssp compatibility analysis
- [PERFORMANCE.md](docs/PERFORMANCE.md) - Performance characteristics and optimization details
- [SIMD_IMPLEMENTATION.md](docs/SIMD_IMPLEMENTATION.md) - SIMD implementation notes

## License

MIT License

## References

- [DSSP algorithm](https://swift.cmbi.umcn.nl/gv/dssp/)
- [PDB-REDO/dssp](https://github.com/PDB-REDO/dssp) - Original C++ implementation
- [Kabsch & Sander (1983)](https://doi.org/10.1002/bip.360221211) - Original DSSP paper
