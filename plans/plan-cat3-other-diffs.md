# Plan: Category 3 - Other SS Differences

## Problem

Various other secondary structure differences not related to E/B assignment.

## Affected Files

### 3a. Helix vs Turn (6j4w)

| File | Residue | zig | mkdssp | Notes |
|------|---------|-----|--------|-------|
| 6j4w | 124 | H | T | ILE - helix vs turn |

**Hypothesis**: Edge case in helix detection. Zig may be extending a helix one residue too far, or mkdssp is assigning turn instead.

### 3b. Turn vs Bend (6zhe)

| File | Residue | zig | mkdssp | Notes |
|------|---------|-----|--------|-------|
| 6zhe | 9423 | T | S | ASP - turn vs bend |
| 6zhe | 9424 | T | S | ASP - turn vs bend |

**Hypothesis**: Difference in turn/bend classification. Turn requires H-bond, bend is geometry-based.

### 3c. PP Helix vs Extended (6uwi)

| File | Residue | zig | mkdssp | Notes |
|------|---------|-----|--------|-------|
| 6uwi | 6826-6827 | P | E | THR-PRO |
| 6uwi | 7469-7470 | P | E | THR-PRO |
| 6uwi | ... | P | E | ~16 more residues |

**Hypothesis**: PP helix (polyproline II helix) detection criteria differs. Zig may be detecting PP helix where mkdssp doesn't.

### 3d. Coil vs Extended (6yba)

| File | Residue | zig | mkdssp | Notes |
|------|---------|-----|--------|-------|
| 6yba | 2465-2466 | ' ' | E | PHE-ARG |
| 6yba | 2712 | ' ' | E | VAL |

**Hypothesis**: Zig not detecting bridges that mkdssp detects. May be H-bond detection issue.

### 3e. Complex pattern (6rjy)

| File | Residue | zig | mkdssp | Notes |
|------|---------|-----|--------|-------|
| 6rjy | 109 | E | B | VAL |
| 6rjy | 110 | E | T | GLY |
| 6rjy | 111 | E | S | GLN |
| 6rjy | 112 | E | S | GLY |

**Hypothesis**: Multiple issues in one region. Zig assigns E to all, mkdssp has varied assignments.

## Investigation Priority

1. **6yba (Coil vs E)** - Missing bridge detection (simplest to diagnose)
2. **6j4w (H vs T)** - Single residue helix edge case
3. **6zhe (T vs S)** - Turn vs bend classification
4. **6uwi (P vs E)** - PP helix detection (may be acceptable variation)
5. **6rjy (Complex)** - Tackle after understanding other patterns

## Investigation Steps

### For each case:

1. Extract the specific residue data from both outputs
2. Check H-bond data for those residues
3. Compare with dssp.cpp logic
4. Identify the specific condition causing the difference

## Files to Examine

- `src/helix.zig` - Helix detection (3-turn, 4-turn, 5-turn, PP)
- `src/turn.zig` - Turn and bend detection
- `src/beta_sheet.zig` - Bridge detection
- `src/secondary_structure.zig` - SS assignment priority

## Success Criteria

- All files show 100% SS match
- No regression in other files

---
- [ ] **DONE** - Category 3 fixed
