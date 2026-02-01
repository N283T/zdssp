# dssp-zig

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

### Comparison with mkdssp

```bash
# Compare specific files
./benchmarks/scripts/compare.py benchmarks/inputs/1abc.json -v

# Compare multiple files
find benchmarks/inputs -name "*.json" | head -100 | xargs ./benchmarks/scripts/compare.py -w 8
```

## Project Structure

- `src/` - Main library source code
- `benchmarks/` - Benchmark scripts and test data
  - `inputs/` - JSON structure files (~240k files)
  - `scripts/` - Python comparison tools
- `plans/` - Implementation plans and notes

## Known Limitations

### Floating-Point Precision at Threshold Boundaries

mkdssp との比較で、ごく稀に (5000ファイル中1件) H-bond エネルギーが閾値 (-0.5 kcal/mol) のちょうど境界にある残基で結果が異なる場合がある。

**例**: 6yba の残基 2465, 2466, 2712

**原因**: IEEE 754 浮動小数点の精度限界
- C++: `-0.500500...` → 丸めて `-0.501` → 閾値通過
- Zig: `-0.500499...` → 丸めて `-0.500` → 閾値通過せず
- 差は約 1e-6 kcal/mol (f32 の精度限界)

**影響**: 実用上は無視できるレベル (5,252,658 残基中 3 残基 = 0.00006%)

詳細: `benchmarks/plans/adaptive-roaming-tarjan.md`
