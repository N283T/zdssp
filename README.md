# dssp-zig

A high-performance Zig implementation of DSSP (Dictionary of Secondary Structure of Proteins), ported from the C++20 [libdssp](https://github.com/PDB-REDO/dssp) library.

## Features

- **Secondary structure assignment**: H (alpha helix), B (beta bridge), E (strand), G (3-10 helix), I (pi helix), P (PP-II helix), T (turn), S (bend)
- **Surface accessibility calculation**: Fibonacci sphere method with 200 test points
- **Multiple input formats**: mmCIF, PDB, JSON
- **Output formats**: JSON, legacy DSSP format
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

## Performance

Benchmarks comparing dssp-zig vs C++ mkdssp (DSSP-only calculation time):

| Protein | Residues | C++ DSSP | Zig DSSP | Speedup |
|---------|----------|----------|----------|---------|
| 1CRN | 46 | 2.3ms | 2.2ms | 1.05x |
| 1HHO | 574 | 16.5ms | 7.4ms | 2.2x |
| 4HHB | 574 | 34.5ms | 13.7ms | 2.5x |
| 1AON | 4872 | 583.1ms | 176.2ms | 3.3x |

See [docs/PERFORMANCE.md](docs/PERFORMANCE.md) for detailed performance analysis.

## Documentation

- [PERFORMANCE.md](docs/PERFORMANCE.md) - Performance characteristics and optimization details
- [SIMD_IMPLEMENTATION.md](docs/SIMD_IMPLEMENTATION.md) - SIMD implementation notes

## License

MIT License

## References

- [DSSP algorithm](https://swift.cmbi.umcn.nl/gv/dssp/)
- [PDB-REDO/dssp](https://github.com/PDB-REDO/dssp) - Original C++ implementation
- [Kabsch & Sander (1983)](https://doi.org/10.1002/bip.360221211) - Original DSSP paper
