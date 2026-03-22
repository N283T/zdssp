# zdssp

Zig implementation of the DSSP algorithm for protein secondary structure assignment.

## Build & Test

```bash
# Build
zig build

# Build optimized
zig build -Doptimize=ReleaseFast

# Run tests
zig build test --summary all
```

## Dependencies

- Zig 0.15+
- C zlib (`-lz`) — linked via build.zig for gzip decompression

## Project Structure

- `src/` - Main library source code
  - `cif/` - Modular CIF tokenizer (char_table, types, tokenizer)
  - `main.zig` - CLI entry point
  - `cli.zig` - Argument parsing and config
  - `log.zig` - Thread-safe logging (mutex-guarded stderr)
  - `dssp.zig` - DSSP algorithm orchestration
  - `mmcif_parser.zig` - Streaming mmCIF parser
  - `mmcif_writer.zig` - mmCIF annotation output
  - `json_writer.zig` - JSON/CSV/TSV/legacy output + OutputFormat enum
  - `thread_pool.zig` - Generic ThreadPool(Context, Result) for parallelism
  - `batch.zig` - Batch processing (Thread.spawn + atomic counter pattern)
  - `neighbor_list.zig` - Spatial hash grid (flat storage, prefix sums)
  - `accessibility.zig` - SASA calculation (multi-level SIMD fallback)
  - `gzip.zig` - C zlib decompression + mmap I/O
- `benchmarks/` - Benchmark scripts and test data
  - `inputs/` - JSON structure files (~240k files)
  - `scripts/` - Python comparison tools
- `testdata/` - Test structure files (mmCIF, PDB)
- `examples/` - Example output files (json, json-flat, legacy, csv, tsv, mmcif)

## Benchmarks

### Warning: Large Dataset

The `benchmarks/inputs/` directory contains **~240,000 JSON structure files**.

**DO NOT:**
- Run `ls benchmarks/inputs/*.json` (argument list too long)
- Pass all files to comparison scripts at once

**DO:**
- Use `find` with `head` to limit files:
  ```bash
  find benchmarks/inputs -name "*.json" | head -100 > /tmp/test_files.txt
  cat /tmp/test_files.txt | xargs ./benchmarks/scripts/compare.py -w 8
  ```
- Test on 100-1000 files first, then scale up if needed

## Known Limitations

### Floating-Point Precision at Threshold Boundaries

mkdssp との比較で、ごく稀に H-bond エネルギーが閾値 (-0.5 kcal/mol) の境界にある残基で結果が異なる。

**確認されている差分** (146,508残基中8残基 = 0.005%):
- 6yba: 3残基 (H-bond閾値)
- 4bpx, 6j4w, 7vs5: 各1残基 (H-bond閾値)
- 6oig: 1残基 (UNK残基のエネルギー差)
- 6uwi: 1残基 (ブリッジソート順 - 下記参照)

### Deterministic Bridge Sorting (zdssp 独自改良)

mkdssp のブリッジソートは `(chain, iBegin)` のみで比較し、iBegin が同じ場合の順序が不定。
zdssp は決定的な結果を保証するため、タイブレーカーを追加:

```
ソート順: chain → iBegin → size (降順) → jBegin
```

詳細: `docs/MKDSSP_COMPATIBILITY.md`

### Gzip Decompression (C zlib workaround)

Zig 0.15 の `std.compress.flate.Decompress` は特定の有効な gzip ファイルでパニックする。
C zlib (`gzopen`/`gzread`/`gzclose`) で回避中。
See: https://github.com/ziglang/zig/issues/25035
TODO: Zig 0.16+ で修正されたら native flate に戻す (2oxd.cif.gz でテスト)

## Reference Projects

- **freesasa-zig** (zsasa): `/Users/nagaet/freesasa-zig/` — SASA計算の最適化パターン参考
- **zexia**: `$(ghq root)/github.com/N283T/zexia/` — CIF パーサー、ThreadPool パターン参考
