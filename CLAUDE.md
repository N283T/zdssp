# zdssp — DSSP protein secondary structure assignment in Zig (follows mkdssp)

## Checks

- `zig build test --summary all` — all tests pass. Use `zig build -Doptimize=ReleaseFast` for anything timed or compared.
- Oracle check: `zdssp` output must match mkdssp's secondary-structure column except for the known cases in `docs/MKDSSP_COMPATIBILITY.md`.
  - Quick check on `testdata/cif` with Homebrew mkdssp (4.4.10 works): run `zig-out/bin/zdssp FILE -f legacy -o z.dssp` and `mkdssp --output-format dssp FILE m.dssp`, then diff column 17 of the residue lines after the `  #  RESIDUE` header.
  - Bulk check: `benchmarks/scripts/compare.py` (uv script) compares JSON output per residue. It runs `zig-out/bin/zdssp` and the forked mkdssp at `benchmarks/external/dssp-bench/build/mkdssp` (build steps in `benchmarks/external/README.md`), on JSON inputs made by `benchmarks/scripts/generate_json.py`.

## Reference & data

- Oracle: mkdssp (PDB-REDO/dssp). The benchmark fork `N283T/dssp-bench` adds timing output and reads the JSON input format.
- `benchmarks/inputs/` and `benchmarks/results/` are gitignored and normally empty; generate inputs before running benchmark or comparison scripts.

## Invariants

- H-bond threshold is energy < -0.5 kcal/mol, as in mkdssp. Residues with energies at that boundary can differ from mkdssp through float rounding; this is accepted, not a bug.
- Bridge sorting is deterministic and deliberately differs from mkdssp, which compares only `(chain, iBegin)` and leaves ties to the sort: zdssp sorts by chain → iBegin → size (descending) → jBegin. Keep the tiebreakers.
- Known residue-level differences and their causes are listed in `docs/MKDSSP_COMPATIBILITY.md`; a new difference outside those categories is a regression.

## Gotchas

- Gzip input is decompressed natively with `std.compress.flate`; there is no C zlib dependency, so do not add one.
