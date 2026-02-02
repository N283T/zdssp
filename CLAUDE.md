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

mkdssp との比較で、ごく稀に H-bond エネルギーが閾値 (-0.5 kcal/mol) の境界にある残基で結果が異なる。

**確認されている差分** (146,508残基中8残基 = 0.005%):
- 6yba: 3残基 (H-bond閾値)
- 4bpx, 6j4w, 7vs5: 各1残基 (H-bond閾値)
- 6oig: 1残基 (UNK残基のエネルギー差)
- 6uwi: 1残基 (ブリッジソート順 - 下記参照)

**原因**: IEEE 754 浮動小数点の精度限界 + ハード閾値設計
- DSSP: `energy < -0.5` で「H-bond存在」を二値判定
- -0.5001 vs -0.4999 で結果が反転
- 0.001 kcal/mol の差は実験精度 (~0.1 kcal/mol) より遥かに小さい

### Deterministic Bridge Sorting (dssp-zig 独自改良)

mkdssp のブリッジソートは `(chain, iBegin)` のみで比較し、iBegin が同じ場合の順序が不定。
dssp-zig は決定的な結果を保証するため、タイブレーカーを追加:

```
ソート順: chain → iBegin → size (降順) → jBegin
```

**設計意図**:
- 大きいブリッジを先に処理 → より大きなラダーを形成しやすい
- 結果が常に決定的 (ソートアルゴリズムに依存しない)

**mkdssp との差分** (6uwi):
- 6uwi の残基 13643 は mkdssp='E', dssp-zig='B'
- mkdssp の 'E' は不定ソート順による偶然の結果
- dssp-zig は大きいブリッジ優先で一貫した 'B' を出力

**影響**: 実用上は無視できる
- シート/ストランド構造は正しく検出
- 生物学的解釈に影響なし

詳細: `docs/MKDSSP_COMPATIBILITY.md`
