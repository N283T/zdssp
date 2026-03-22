# zdssp

A high-performance Zig implementation of DSSP (Dictionary of Secondary Structure of Proteins), ported from the C++20 [libdssp](https://github.com/PDB-REDO/dssp) library.

## Features

- **Secondary structure assignment**: H (alpha helix), B (beta bridge), E (strand), G (3-10 helix), I (pi helix), P (PP-II helix), T (turn), S (bend)
- **Surface accessibility calculation**: Fibonacci sphere method with 200 test points
- **Multiple input formats**: mmCIF, PDB, JSON (supports gzip compression: `.pdb.gz`, `.cif.gz`)
- **Multiple output formats**: JSON, JSON flat, legacy DSSP, CSV, TSV, mmCIF annotation
- **Batch processing**: Process entire directories with file-level or residue-level parallelism
- **Multi-threaded**: Configurable thread count for accessibility calculation
- **Performance**: 2-3x faster than C++ DSSP on DSSP-only calculation

## Requirements

- Zig 0.15.0 or later
- zlib (`-lz`, available on all major platforms)

## Installation

```bash
git clone https://github.com/N283T/zdssp.git
cd zdssp
zig build -Doptimize=ReleaseFast
```

## Usage

```bash
# Basic usage (mmCIF input, JSON output to stdout)
zdssp structure.cif

# PDB input with legacy DSSP output
zdssp structure.pdb -f legacy

# CSV output for data analysis
zdssp structure.cif -f csv -o result.csv

# Compact JSON (flat array, no nesting)
zdssp structure.cif -f json-flat

# Annotate mmCIF with DSSP results
zdssp structure.cif -f mmcif -o annotated.cif

# Control thread count (0 = auto, 1 = single-threaded)
zdssp structure.cif --n-threads=4

# Show timing breakdown
zdssp structure.cif --timing

# Gzip compressed files are automatically decompressed
zdssp structure.cif.gz
```

### Output Formats

| Format | Flag | Description |
|--------|------|-------------|
| `json` | `-f json` | Full JSON with statistics, hbonds, and per-residue details (default) |
| `json-flat` | `-f json-flat` | Flat JSON array, one compact object per residue |
| `legacy` | `-f legacy` | Classic fixed-width DSSP format (mkdssp compatible) |
| `csv` | `-f csv` | Comma-separated values with header |
| `tsv` | `-f tsv` | Tab-separated values with header |
| `mmcif` | `-f mmcif` | Source mmCIF with `_atom_site.dssp_ss` + `_dssp_residue` category |

See `examples/` for sample outputs in each format.

### Options

| Option | Description |
|--------|-------------|
| `-i, --input FILE` | Input structure file |
| `-o, --output FILE` | Output file (default: stdout) |
| `-f, --format FORMAT` | Output format (default: json) |
| `--input-format FMT` | Input format: `json`, `cif`, `mmcif`, or `pdb` (auto-detected) |
| `--model N` | Model number to process (default: 1) |
| `--no-accessibility` | Skip surface accessibility calculation |
| `--pp-stretch N` | PP-II helix stretch length: 2 or 3 (default: 3) |
| `--n-threads N` | Number of threads (default: auto-detect) |
| `--timing` | Show timing breakdown |
| `--timing-json FILE` | Write timing data to JSON file |
| `-h, --help` | Show help |

### Batch Processing

Process all structure files in a directory:

```bash
# Process all files in a directory
zdssp input_dir/ --output-dir output_dir/

# CSV output for batch analysis
zdssp input_dir/ --output-dir output_dir/ -f csv

# Recursively process subdirectories
zdssp input_dir/ --output-dir output_dir/ --recursive

# Use residue-level parallelism (best for few large files)
zdssp input_dir/ --output-dir output_dir/ --parallelism residue

# Quiet mode (suppress progress output)
zdssp input_dir/ --output-dir output_dir/ --quiet
```

| Option | Description |
|--------|-------------|
| `--output-dir DIR` | Output directory (enables batch mode) |
| `--parallelism MODE` | `file` (default, parallel files) or `residue` (parallel residues) |
| `-r, --recursive` | Recursively scan subdirectories |
| `-q, --quiet` | Suppress progress output |

## Project Structure

```
src/
  main.zig             CLI entry point
  cli.zig              Argument parsing and config
  log.zig              Thread-safe logging
  dssp.zig             DSSP algorithm orchestration
  hbond.zig            H-bond energy calculation
  helix.zig            Helix detection
  beta_sheet.zig       Beta sheet detection
  accessibility.zig    Surface accessibility (SIMD + multi-threaded)
  geometry.zig         Dihedral angle calculations
  cif/                 CIF tokenizer (modular)
  mmcif_parser.zig     mmCIF parser (streaming)
  pdb_parser.zig       PDB parser
  json_parser.zig      JSON input parser
  json_writer.zig      JSON/CSV/TSV/legacy output
  mmcif_writer.zig     mmCIF annotation output
  neighbor_list.zig    Spatial hash grid (flat storage)
  simd.zig             SIMD utilities
  thread_pool.zig      Generic thread pool
  batch.zig            Batch processing
  gzip.zig             Gzip decompression (C zlib) + mmap I/O
```

## Performance

Benchmarks comparing zdssp vs C++ mkdssp (DSSP-only calculation time):

| Protein | Residues | C++ DSSP | Zig DSSP | Speedup |
|---------|----------|----------|----------|---------|
| 1CRN | 46 | 2.3ms | 2.2ms | 1.05x |
| 1HHO | 574 | 16.5ms | 7.4ms | 2.2x |
| 4HHB | 574 | 34.5ms | 13.7ms | 2.5x |
| 1AON | 4872 | 583.1ms | 176.2ms | 3.3x |

See [docs/PERFORMANCE.md](docs/PERFORMANCE.md) for detailed performance analysis.

## Compatibility with mkdssp

zdssp produces results that are **99.99%+ identical** to the reference C++ implementation (mkdssp). In extensive testing across ~5 million residues, only 8 residues showed differences (0.00015%).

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
