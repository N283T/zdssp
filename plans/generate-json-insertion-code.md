# Plan: Fix generate_json.py insertion code handling

## Problem

`generate_json.py` ignores insertion codes (`seqid.icode`), causing residues like `A:40` and `A:40A` to both become `seq_id: 40` in JSON output.

### Current behavior

```python
# generate_json.py:143
"seq_id": residue.seqid.num,  # ignores icode
```

### Impact

| Source | Residues | seq_id 40 area |
|--------|----------|----------------|
| mmCIF (102l) | 163 | A:40:ASN + A:40A:ALA |
| JSON output | 163 | Two entries with seq_id=40 |
| mkdssp (JSON) | 162 | Duplicate removed |
| dssp_zig (JSON) | 162 | Duplicate removed |

We lose one residue due to duplicate seq_id.

## Options

### Option A: Add `ins_code` field to JSON

```python
result: dict[str, Any] = {
    "chain_id": chain_id,
    "seq_id": residue.seqid.num,
    "ins_code": residue.seqid.icode if residue.seqid.icode else None,
    "compound_id": residue.name,
    "atoms": atoms,
}
```

**Pros:**
- Preserves original PDB numbering
- Can reconstruct original structure

**Cons:**
- Requires changes to dssp_zig JSON parser
- Requires changes to mkdssp JSON parser
- Need to decide how to use ins_code for residue identity

### Option B: Use sequential index as seq_id

```python
for i, residue in enumerate(polymer):
    result = {
        "chain_id": chain_id,
        "seq_id": i + 1,  # Sequential, guaranteed unique
        "pdb_seq_id": residue.seqid.num,  # Original for reference
        "ins_code": residue.seqid.icode if residue.seqid.icode else None,
        ...
    }
```

**Pros:**
- seq_id always unique, no duplicates
- Simpler logic in DSSP implementations
- Original numbering preserved in separate fields

**Cons:**
- seq_id no longer matches PDB numbering
- May confuse users expecting PDB residue numbers

### Option C: Combine seq_id and ins_code into string

```python
"seq_id": f"{residue.seqid.num}{residue.seqid.icode}".strip(),  # "40" or "40A"
```

**Pros:**
- Single field, unique per residue
- Human-readable

**Cons:**
- Changes seq_id type from int to string
- Breaking change for all consumers

## Recommendation

**Option A** with the following approach:

1. Add `ins_code` field to JSON output (nullable)
2. Update dssp_zig to:
   - Parse `ins_code` from JSON
   - Use `(chain_id, seq_id, ins_code)` as unique key
3. Update mkdssp JSON loader similarly
4. Keep backward compatibility: if `ins_code` is missing, treat as empty

## Tasks

1. [ ] Update `generate_json.py` to output `ins_code`
2. [ ] Update `dssp_zig` JSON parser to read `ins_code`
3. [ ] Update residue identity to include `ins_code`
4. [ ] Update `mkdssp` JSON loader (benchmarks/external)
5. [ ] Regenerate affected JSON files in benchmarks/inputs
6. [ ] Run comparison to verify 163 residues for 102l
7. [ ] Update tests

## Files to modify

- `benchmarks/scripts/generate_json.py`
- `src/json_parser.zig`
- `src/dssp.zig` (filterCompleteResidues key)
- `benchmarks/external/dssp-bench/src/mkdssp.cpp` (load_json_structure)

## Questions to resolve

1. Should we regenerate all 240k JSON files?
2. Do we need migration for existing JSON files without ins_code?
3. Should SS bond matching also consider ins_code?

---
- [ ] **DONE** - Fix implemented and verified
