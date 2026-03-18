# Plan: Category 2 - B vs E/Coil/Turn Differences

## Problem

Zig assigns `ss='B'` (beta bridge) when mkdssp assigns something else:
- `ss='E'` (extended strand)
- `ss=' '` (coil)
- `ss='T'` (turn)

## Affected Files

| File | Residue | zig | mkdssp | Notes |
|------|---------|-----|--------|-------|
| 4apw | 2422 | B | E | GLN - opposite of Cat1 |
| 6r70 | 4543 | B | ' ' | PHE - zig sees bridge, mkdssp doesn't |
| 6r70 | 4549 | B | ' ' | LEU - zig sees bridge, mkdssp doesn't |
| 6u2w | 4609 | B | T | PRO - bridge vs turn |
| 6u2w | 4611 | B | ' ' | ILE - bridge vs coil |
| 6u2w | 7873 | B | T | PRO - bridge vs turn (duplicate) |
| 6u2w | 7875 | B | ' ' | ILE - bridge vs coil (duplicate) |

## Background

- `ss='B'`: Isolated beta bridge (i_len == 1)
- `ss='E'`: Part of extended ladder (i_len > 1)
- `ss=' '`: No secondary structure (coil)
- `ss='T'`: Turn (hydrogen-bonded turn)

## Hypotheses

### 4apw (B vs E)
Same as Category 1 but reversed - mkdssp merged but zig didn't.
May be related to the strict inequality fix.

### 6r70, 6u2w (B vs coil/turn)
Zig detects a bridge that mkdssp doesn't detect.
Possible causes:
1. H-bond energy calculation difference
2. Bridge pattern detection difference
3. Different residue filtering

## Investigation Steps

### Step 1: Analyze 4apw (B vs E case)

```bash
# Compare bridge data for residue 2422
```

Check if this is the reverse of the bulge merge fix.

### Step 2: Analyze 6r70 (B vs coil case)

- What bridge does zig detect at residues 4543, 4549?
- Why doesn't mkdssp detect it?
- Check H-bond energies for these residues

### Step 3: Analyze 6u2w (B vs turn case)

- Similar to 6r70 but with turn assignment
- Check if turn assignment should take priority over bridge

## Files to Examine

- `src/beta_sheet.zig` - Bridge detection (testBridge function)
- `src/hbond.zig` - H-bond energy calculation
- `src/secondary_structure.zig` - SS priority/assignment

## Success Criteria

- All 3 files in this category show 100% SS match
- No regression in other files

---
- [ ] **DONE** - Category 2 fixed
