# Secondary Structure Differences Investigation

## Overview

After fixing the bulge merge overlap check (PR #29), 14 files still have SS differences between zig and mkdssp.

**Total: 52 residue differences across 14 files (99.96% match rate)**

## Categories

### Category 1: E vs B (zig='E', mkdssp='B') - 7 files, ~18 diffs

Zig assigns Extended (E) when mkdssp assigns Beta Bridge (B).
This is the **opposite** of the bulge merge issue we fixed.

| File | Residues | Pattern |
|------|----------|---------|
| 6oig | 6826 (UNK) | Single residue |
| 8oj5 | 4994-4995 | 2 consecutive |
| 8pnn | 8244-8245 | 2 consecutive |
| 9gy4 | 6404-6405 | 2 consecutive |
| 9l5s | 3392 | Single residue |
| 9m6h | 745-746, 2407-2408, 7393+ | Multiple pairs |
| 6uwi | 2464 | Single (part of larger diff) |

**Hypothesis**: Zig is merging bridges that mkdssp doesn't, or bridge length calculation differs.

### Category 2: B vs E/coil/turn (zig='B', mkdssp='E'/''/'T') - 3 files, ~7 diffs

Zig assigns Beta Bridge (B) when mkdssp assigns something else.

| File | Residues | zig | mkdssp |
|------|----------|-----|--------|
| 4apw | 2422 | B | E |
| 6r70 | 4543, 4549 | B | ' ' (coil) |
| 6u2w | 4609, 7873 | B | T (turn) |
| 6u2w | 4611, 7875 | B | ' ' (coil) |

**Hypothesis**: Bridge detection differences or bridge validation criteria.

### Category 3: Helix/Turn/Bend differences - 2 files, ~4 diffs

| File | Residues | zig | mkdssp | Type |
|------|----------|-----|--------|------|
| 6j4w | 124 | H | T | Helix vs Turn |
| 6zhe | 9423-9424 | T | S | Turn vs Bend |

**Hypothesis**: Edge cases in helix/turn/bend boundary detection.

### Category 4: PP Helix vs Extended - 1 file, ~20 diffs

| File | Residues | zig | mkdssp |
|------|----------|-----|--------|
| 6uwi | 6826-6827, 7469-7470, etc. | P | E |

**Hypothesis**: PP helix detection criteria differs.

### Category 5: Coil vs Extended - 1 file, 3 diffs

| File | Residues | zig | mkdssp |
|------|----------|-----|--------|
| 6yba | 2465-2466, 2712 | ' ' | E |

**Hypothesis**: Zig not detecting bridges that mkdssp detects.

### Category 6: Complex patterns - 1 file, 4 diffs

| File | Residues | zig | mkdssp |
|------|----------|-----|--------|
| 6rjy | 109-112 | E,E,E,E | B,T,S,S |

**Hypothesis**: Multiple issues combining in one region.

## Investigation Priority

1. **Category 1 (E vs B)** - Most common, likely related to bridge merging/length
2. **Category 2 (B vs other)** - Bridge detection issues
3. **Category 5 (Coil vs E)** - Missing bridge detection
4. **Category 3-4** - Helix/turn/bend edge cases
5. **Category 6** - Complex, tackle after others

## Plan Files

- `plan-cat1-e-vs-b.md` - E vs B investigation
- `plan-cat2-b-vs-other.md` - B vs other investigation
- `plan-cat3-helix-turn.md` - Helix/Turn/Bend investigation

---
- [ ] **DONE** - All categories investigated and fixed
