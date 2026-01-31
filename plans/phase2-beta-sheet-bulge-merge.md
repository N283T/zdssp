# Phase 2: Beta Sheet Bulge Merge Fix

## Status: COMPLETED ✓

## Problem Summary

8 files had SS differences where mkdssp assigns E (strand) but dssp_zig assigns B/S/T/' '.

### Affected Files (All now 100% match)
| File | Diffs (before) | Diffs (after) |
|------|----------------|---------------|
| 1fpi.json | 3 | 0 |
| 1frp.json | 3 | 0 |
| 4fzq.json | 5 | 0 |
| 5q04.json | 15 | 0 |
| 6nvr.json | 8 | 0 |
| 6qo2.json | 8 | 0 |
| 6qoi.json | 8 | 0 |
| 7cm9.json | 9 | 0 |

## Root Causes Found

### Issue 1: Non-deterministic bridge sort order

When two bridges have the same i-index, their relative order was undefined because the sort comparison only used (chain_id, iBegin()). This caused different merge results compared to mkdssp.

**Fix**: Added jBegin() as a tiebreaker in Bridge.lessThan():
```zig
fn lessThan(_: void, a: Bridge, b: Bridge) bool {
    // ... chain comparison ...
    if (a.iBegin() != b.iBegin()) {
        return a.iBegin() < b.iBegin();
    }
    // Tiebreaker: sort by jBegin to ensure deterministic order
    return a.jBegin() < b.jBegin();
}
```

### Issue 2: Bulge merge condition too strict

The bulge condition required `jbj > jei` but should allow `jbj >= jei` to handle cases where two bridges share the same j-index.

**Before (incorrect):**
```zig
is_bulge = (jbj > jei and jbj - jei < 6 and ibj > iei and ibj - iei < 3) or
    (jbj > jei and jbj - jei < 3);
```

**After (correct):**
```zig
is_bulge = (jbj >= jei and jbj - jei < 6 and ibj > iei and ibj - iei < 3) or
    (jbj >= jei and jbj - jei < 3);
```

## Files Modified

- `src/beta_sheet.zig:87-99` - Added jBegin() tiebreaker to Bridge.lessThan()
- `src/beta_sheet.zig:222-229` - Fixed bulge merge condition from `>` to `>=`

## Results

| Test Set | Match Rate |
|----------|------------|
| 8 affected files | 100.00% |
| 1000 random files | 100.00% |
| 5000 random files | 100.00% |
| Unit tests | 109/109 passed |

---
- [x] **DONE** - Phase complete
