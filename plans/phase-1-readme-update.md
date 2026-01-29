# Phase 1: README Update

## Goal

Update README.md to document batch processing mode and Python bindings.

## Tasks

- [x] Add batch processing section
  - Document `--output-dir` flag
  - Document `--input-format` flag
  - Document `--parallelism` flag (file vs residue)
  - Document `--n-threads` flag
  - Add usage examples for batch mode
- [x] Add Python bindings section
  - Document installation (`pip install dssp-zig`)
  - Document `calculate_from_file()` function
  - Document `calculate()` function
  - Document `calculate_batch()` function
  - Add Python usage examples
- [x] Update features list
  - Add batch processing to features
  - Add Python bindings to features
- [x] Add performance notes
  - Document file-level vs residue-level parallelism tradeoffs
  - Add benchmark results if available

## Notes

- Keep documentation concise and example-driven
- Follow existing README style
- Include both CLI and Python examples

---
- [x] **DONE** - Phase complete
