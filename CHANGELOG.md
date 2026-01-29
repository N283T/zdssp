# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added
- Multi-threaded surface accessibility calculation with `--n-threads` option
- SIMD-optimized distance calculations (8-wide batch processing)
- Spatial hash grid for O(N) neighbor finding
- mmCIF parser for direct structure file input
- PDB parser for direct structure file input
- `--timing` flag for performance benchmarking
- Pre-computed AABBs for early rejection in neighbor search

### Changed
- **BREAKING**: Default `pp_stretch` changed from 2 to 3 (matches C++ mkdssp)
- **BREAKING**: Default `prefer_pi_helices` changed from false to true (matches C++ mkdssp)
- Accessibility calculation now uses SIMD by default (~7-10x faster)
- Legacy output format improved for better C++ DSSP compatibility

### Removed
- Unused `ThreadPool` module (direct `std.Thread.spawn()` is used instead)

### Fixed
- Legacy output format now matches C++ DSSP character-by-character

## [0.0.1] - 2024-XX-XX

### Added
- Initial DSSP implementation in Zig
- JSON input/output support
- Secondary structure assignment (H, B, E, G, I, P, T, S)
- Surface accessibility calculation
- H-bond energy calculation
- Beta sheet detection (bridges, ladders, sheets)
- Helix detection (alpha, 3-10, pi, PP-II)
