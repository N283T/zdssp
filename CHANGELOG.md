# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- **Output formats**: CSV, TSV, JSON flat, mmCIF annotation (`--format csv|tsv|json-flat|mmcif`)
- **mmCIF annotation output**: `_atom_site.dssp_ss` column + `_dssp_residue` category
- **Generic ThreadPool module** for parallel work distribution (used by accessibility)
- **Thread-safe logging module** (`src/log.zig`) with quiet mode support
- **CLI argument parser** extracted to `src/cli.zig`
- **mmCIF writer** (`src/mmcif_writer.zig`) for annotated mmCIF output
- **Memory-mapped file I/O** for batch processing (zero-copy on POSIX)
- **Multi-level SIMD fallback**: 16→8→4→scalar chain for accessibility
- **Flat cell list** with prefix sums for cache-efficient neighbor lookup
- Example output files in `examples/` directory
- Multi-threaded surface accessibility calculation with `--n-threads` option
- Spatial hash grid for O(N) neighbor finding
- mmCIF parser for direct structure file input
- PDB parser for direct structure file input
- `--timing` and `--timing-json` flags for performance benchmarking
- Pre-computed AABBs for early rejection in neighbor search

### Changed
- **BREAKING**: Minimum Zig version raised to 0.17.1
- **BREAKING**: Default `pp_stretch` changed from 2 to 3 (matches C++ mkdssp)
- **BREAKING**: Default `prefer_pi_helices` changed from false to true (matches C++ mkdssp)
- Gzip decompression switched from Zig std.compress.flate to C zlib (workaround for Zig 0.15 bug)
- CIF tokenizer modularized into `src/cif/` directory
- Batch processing aligned with freesasa-zig patterns (direct Thread.spawn, smp_allocator)
- Output write buffer increased from 8KB to 256KB for reduced syscalls
- mmCIF parser streams directly into Residue structs (eliminated TempAtom intermediate)
- Accessibility calculation now uses SIMD by default
- Legacy output format improved for better C++ DSSP compatibility

### Fixed
- Gzip decompression crash on certain valid files (2oxd.cif.gz) via C zlib workaround
- Thread spawn partial failure now properly joins already-spawned threads
- Zero-initialized batch results prevent UB on double OOM

## [0.0.1] - 2024-XX-XX

### Added
- Initial DSSP implementation in Zig
- JSON input/output support
- Secondary structure assignment (H, B, E, G, I, P, T, S)
- Surface accessibility calculation
- H-bond energy calculation
- Beta sheet detection (bridges, ladders, sheets)
- Helix detection (alpha, 3-10, pi, PP-II)
