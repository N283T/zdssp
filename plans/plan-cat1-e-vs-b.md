# Plan: Category 1 - E vs B Differences

## Problem

Zig assigns `ss='E'` (extended strand) when mkdssp assigns `ss='B'` (beta bridge).

This is the **opposite** of the bulge merge issue we fixed in PR #29.

## Affected Files

| File | Residue(s) | Notes |
|------|------------|-------|
| 6oig | 6826 | UNK residue type |
| 8oj5 | 4994-4995 | ARG-GLY pair |
| 8pnn | 8244-8245 | LYS-GLY pair |
| 9gy4 | 6404-6405 | ARG-GLY pair |
| 9l5s | 3392 | HIS single |
| 9m6h | 745-746, 2407-2408, 7393-7394 | GLY-LYS pairs |
| 6uwi | 2464 | ASP single |

## Background

- `ss='E'` (Extended): Residue is part of a beta ladder with `i_len > 1`
- `ss='B'` (Beta bridge): Residue is part of a beta bridge with `i_len == 1`

If zig gives E and mkdssp gives B, it means:
- Zig thinks the bridge has been extended/merged (i_len > 1)
- mkdssp thinks it's still an isolated bridge (i_len == 1)

## Hypothesis

The bulge merge fix (PR #29) may have been **too permissive**, allowing merges that mkdssp doesn't allow.

Or there's a different bridge merging path that's causing issues.

## Investigation Steps

### Step 1: Analyze a simple case (9l5s - single residue)

```bash
# Run zig with debug output on 9l5s
./zig-out/bin/dssp_zig benchmarks/inputs/9l5s.json -f json -o /tmp/9l5s_zig.json

# Run mkdssp
./benchmarks/external/dssp-bench/build/mkdssp --output-format json \
  benchmarks/inputs/9l5s.json /tmp/9l5s_mkdssp.json

# Compare residue 3392
```

### Step 2: Check bridge data for residue 3392

- What bridges involve residue 3392?
- What is the i_len for those bridges?
- Was there a bulge merge?

### Step 3: Compare with mkdssp behavior

- Does mkdssp create the same bridges?
- Does mkdssp merge them differently?

### Step 4: Identify root cause

- If bulge merge is too permissive, tighten the condition
- If bridge extension is different, compare with dssp.cpp

## Files to Examine

- `src/beta_sheet.zig` - Bridge creation and merging
- Reference: dssp.cpp bridge/ladder logic

## Test Cases

Start with simplest case:
1. `9l5s.json` - Single residue difference (HIS 3392)

Then validate with others:
2. `8oj5.json` - 2 consecutive residues
3. `9m6h.json` - Multiple pairs

## Success Criteria

- All 7 files in this category show 100% SS match
- No regression in other files

---
- [ ] **DONE** - Category 1 fixed
