# Beta Sheet Algorithm Alignment with mkdssp

## Problem

dssp_zig と mkdssp で二次構造の B (isolated bridge) vs E (extended strand) の判定に差異がある。

10ファイルのテストで約94%の一致率。差異は主にβ構造の分類。

## Root Cause

### 1. ブリッジのソート順序

**mkdssp** (dssp.cpp:934):
```cpp
std::ranges::sort(bridges, std::less<>());
// ソート基準 (line 230):
// chainI → i.front() の順でソート
```

**dssp_zig** (beta_sheet.zig):
- ソートなし
- pairs の処理順序に依存してブリッジを作成

### 2. チェーンブレイクのチェック

**mkdssp** (dssp.cpp:950-951):
```cpp
NoChainBreak(inResidues[std::min(ibi, ibj)], inResidues[std::max(iei, iej)]) == false or
NoChainBreak(inResidues[std::min(jbi, jbj)], inResidues[std::max(jei, jej)]) == false
```
マージ対象の全範囲でチェーンブレイクがないことを確認。

**dssp_zig**:
- bulge マージ時にこのチェックがない

## Fix Plan

### Step 1: Add bridge sorting before bulge merging

```zig
// After collecting all bridges, sort by chain and i-index
std.sort.sort(Bridge, bridges.items, {}, struct {
    fn lessThan(_: void, a: Bridge, b: Bridge) bool {
        // Compare by chain first, then by first i-index
        // Need to add chain_id to Bridge struct
    }
}.lessThan);
```

### Step 2: Add chain break check in bulge merging

```zig
// In the bulge merging loop, add:
if (!residue_mod.noChainBreak(residues, @min(ibi, ibj), @max(iei, iej))) continue;
if (!residue_mod.noChainBreak(residues, @min(jbi, jbj), @max(jei, jej))) continue;
```

### Step 3: Test with compare.py

```bash
./benchmarks/scripts/compare.py benchmarks/inputs/ --output-csv results.csv
# 目標: 99%+ 一致率
```

## Files to Modify

- `src/beta_sheet.zig`
  - Add chain_id to Bridge struct
  - Add sorting before bulge merge
  - Add chain break check in bulge merge loop

## Related

- compare.py PR: #20
- mkdssp source: benchmarks/external/dssp-bench/libdssp/src/dssp.cpp

## Results

Tested with 1000 files:
- 860/884 files with matching residue count have perfect SS match (97.3%)
- 24 files with minor differences (99%+ match rates)
- 116 files have residue count mismatch (separate issue)

## Changes Made

1. Added `chain_id` to Bridge struct for sorting
2. Added bridge sorting before bulge merge (by chain, then i-index)
3. Added chain break check in bulge merge loop
4. Fixed SS assignment to fill gaps (all residues from front to back)

---
- [x] **DONE** - Fix implemented and verified
