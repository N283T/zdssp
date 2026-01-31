# Phase 1: PPII Helix Detection Fix

## Goal
Fix PPII helix (P) detection to match mkdssp behavior and achieve 100% compatibility.

## Status: COMPLETED ✓

## Root Cause (Actual)

The initial analysis was incorrect. The actual issue was in `calculateGeometry()` (not `calculatePPHelices()`).

### The Real Problem

In `src/residue.zig`, the phi/psi/omega calculation conditions were wrong:

**Before (incorrect):**
```zig
// phi: C(i-1) - N(i) - CA(i) - C(i)
if (i > 0 and residues[i - 1].chain_break == .none and res.chain_break == .none) {
    res.phi = ...;
}

// psi: N(i) - CA(i) - C(i) - N(i+1)
if (i + 1 < n and res.chain_break == .none and residues[i + 1].chain_break == .none) {
    res.psi = ...;
}
```

**After (correct):**
```zig
// phi: C(i-1) - N(i) - CA(i) - C(i)
// res.chain_break indicates break *before* this residue, so only check res.chain_break
if (i > 0 and res.chain_break == .none) {
    res.phi = ...;
}

// psi: N(i) - CA(i) - C(i) - N(i+1)
// residues[i+1].chain_break indicates break before residues[i+1] (i.e., between i and i+1)
if (i + 1 < n and residues[i + 1].chain_break == .none) {
    res.psi = ...;
}
```

### Why This Matters

- `chain_break` indicates a break **before** that residue
- For phi calculation (uses prev.C), we only need to check if there's a break before the current residue
- For psi calculation (uses next.N), we only need to check if there's a break before the next residue
- The old code incorrectly checked `residues[i-1].chain_break` for phi, which prevented phi calculation for residues at the start of a new chain

### Example: 2xwr.json

- idx=198 (chain A, seq=201, LEU)
- idx=199 (chain B, seq=3, TRP) ← chain_break = .new_chain
- idx=200 (chain B, seq=4, PRO) ← phi was NOT calculated due to bug
- idx=201 (chain B, seq=5, LEU)
- idx=202 (chain B, seq=6, SER)

Without phi at idx=200, PPII detection for residues 200-202 failed.

## Results

| Test | Before | After |
|------|--------|-------|
| 2xwr.json | 99.25% (3 diffs) | 100.00% ✓ |
| 8q55.json | <100% | 100.00% ✓ |
| 100 files | 99.97% | 100.00% ✓ |
| 1000 files | ~99.97% | 100.00% (999/1000 perfect) |
| 5000 files | - | 100.00% (4992/5000 perfect) |

Note: Remaining 8 files have non-PPII differences (beta sheet vs bend).

## Files Modified
- `src/residue.zig:154-167` - Fixed phi/psi/omega chain_break conditions

---
- [x] **DONE** - Phase complete
