# Phase 5: Test Coverage Expansion

## Goal

Expand test coverage for both Zig and Python code to ensure reliability.

## Tasks

### Zig Tests
- [ ] Add unit tests for core modules
  - dssp.zig: secondary structure assignment
  - hydrogen_bond.zig: H-bond detection
  - accessibility.zig: surface area calculation
- [ ] Add integration tests
  - Test with various PDB structures
  - Test with various mmCIF structures
  - Compare results with reference DSSP output
- [ ] Add batch processing tests
  - Test parallel processing correctness
  - Test error handling with invalid files
  - Test mixed file formats
- [ ] Add edge case tests
  - Empty files
  - Single residue structures
  - Missing atoms
  - Chain breaks
  - Multiple models

### Python Tests
- [ ] Expand type parsing tests
  - Test all Residue fields
  - Test HBond parsing with various values
  - Test BetaPartner parsing
- [ ] Add more integration tests
  - Test with PDB format
  - Test with different models
  - Test thread options
- [ ] Add batch processing tests
  - Test output directory handling
  - Test error aggregation
  - Test throughput calculation
- [ ] Add error handling tests
  - Test malformed JSON handling
  - Test partial batch failures

### Reference Data
- [ ] Collect reference structures
  - Small proteins (crambin, insulin)
  - Large proteins (lysozyme, hemoglobin)
  - Structures with various secondary structures
- [ ] Generate reference DSSP outputs
  - Use canonical DSSP implementation
  - Store expected results for comparison

## Test Structure

```
test_data/
├── pdb/
│   ├── 1crn.pdb
│   ├── 2ins.pdb
│   └── ...
├── cif/
│   ├── 1crn.cif
│   ├── 2ins.cif
│   └── ...
└── reference/
    ├── 1crn.dssp
    ├── 2ins.dssp
    └── ...
```

## Notes

- Target 80%+ code coverage
- Focus on edge cases and error paths
- Use property-based testing where applicable

---
- [ ] **DONE** - Phase complete
