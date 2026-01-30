# Residue Filtering Alignment

## Problem

dssp_zig and mkdssp handle incomplete residues differently, causing residue count mismatches.

**Example**: 102l.json shows 163 residues in dssp_zig but 162 in mkdssp.

| Implementation | Behavior |
|----------------|----------|
| **mkdssp** | Removes incomplete residues with `std::erase_if()` before processing |
| **dssp_zig** | Keeps all residues, marks incomplete ones with `complete = false` |

## Root Cause

### mkdssp (dssp.cpp:1456-1460)

```cpp
for (auto &residue : mResidues)
    residue.finish();

std::erase_if(mResidues, [](const dssp::residue &r)
    { return not r.mComplete; });  // Removes incomplete residues!
```

After this line:
- Only complete residues remain in `mResidues`
- All downstream calculations (H-bonds, helices, sheets) operate on complete residues only
- JSON output contains only complete residues

### dssp_zig (dssp.zig:135)

```zig
const residues = parse_result.residues;  // NO FILTERING
```

All residues are kept:
- `total_residues` counts ALL residues (complete + incomplete)
- `complete_residues` is a separate counter
- Incomplete residues participate in all calculations

## Impact

1. **Residue count mismatch** in output JSON
2. **H-bond calculations** may include incomplete residues
3. **Secondary structure assignment** may include incomplete residues
4. **Statistics** semantics differ:
   - dssp_zig: `total_residues` = all residues
   - mkdssp: `count.residues` = complete only

## Fix Plan

### Option A: Filter incomplete residues after parsing (Recommended)

Add filtering step in `dssp.zig:calculateFromParseResult()`:

```zig
pub fn calculateFromParseResult(
    allocator: Allocator,
    parse_result: json_parser.ParseResult,
    config: DsspConfig,
) CalculateError!DsspResult {
    // Filter to only complete residues (matching mkdssp behavior)
    var complete_residues = std.ArrayList(Residue).init(allocator);
    defer complete_residues.deinit();

    for (parse_result.residues) |res| {
        if (res.complete) {
            try complete_residues.append(res);
        }
    }

    const residues = complete_residues.toOwnedSlice();
    // Continue with filtered residues...
}
```

### Option B: Add completeness filter flag

Add a config option to match either behavior:

```zig
pub const DsspConfig = struct {
    prefer_pi_helices: bool = true,
    min_pp_stretch: u32 = 3,
    filter_incomplete: bool = true,  // NEW: match mkdssp behavior
};
```

## Files to Modify

1. **src/dssp.zig**
   - Add residue filtering before calculations
   - Update statistics to reflect filtered count

2. **src/json_output.zig** (if needed)
   - Output only complete residues

## Verification

After fix, run comparison:
```bash
./benchmarks/scripts/compare.py benchmarks/inputs/ --output-csv results.csv
```

Expected: No more "Residue count mismatch" errors.

## Related

- mkdssp source: `benchmarks/external/dssp-bench/libdssp/src/dssp.cpp:1456-1460`
- Completeness check: `dssp.cpp:371` sets `mComplete` based on backbone atoms

---
- [x] **DONE** - Fix implemented and verified
