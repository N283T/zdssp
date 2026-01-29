# DSSP-Zig Performance Characteristics

## Accessibility Calculation Optimization

### Before: Scalar Implementation
```zig
for (surface_dots.points) |dot| {  // 401 iterations
    for (neighbours) |nb| {         // N neighbors (sequential)
        // Distance calculation and comparison (1 at a time)
    }
}
```
**Complexity**: O(401 × N) scalar distance calculations

### After: SIMD Implementation
```zig
for (surface_dots.points) |dot| {  // 401 iterations
    for (batches of 8) {            // N/8 batches (parallel)
        // Distance calculation for 8 neighbors simultaneously
    }
    for (remainder < 8) {           // < 8 neighbors (sequential)
        // Scalar fallback
    }
}
```
**Complexity**: O(401 × (N/8 + remainder)) with SIMD parallelism

### Theoretical Speedup

| Neighbor Count | Scalar Ops | SIMD Ops | Speedup |
|----------------|------------|----------|---------|
| 8              | 401 × 8 = 3,208 | 401 × 1 = 401 | **8.0x** |
| 16             | 401 × 16 = 6,416 | 401 × 2 = 802 | **8.0x** |
| 24             | 401 × 24 = 9,624 | 401 × 3 = 1,203 | **8.0x** |
| 10             | 401 × 10 = 4,010 | 401 × (1 + 2) = 1,203 | **3.3x** |

Actual speedup depends on:
- CPU cache efficiency
- SIMD instruction latency
- Early exit probability (buried test points)

### Expected Real-World Performance

For typical proteins:
- **Small proteins** (50-100 residues): ~10-15 neighbors/atom → **3-5x speedup**
- **Medium proteins** (200-500 residues): ~15-25 neighbors/atom → **5-7x speedup**
- **Large proteins** (1000+ residues): ~20-30 neighbors/atom → **6-8x speedup**

### CPU-Specific Performance

| CPU Features | Vector Width | Batch Size | Notes |
|--------------|--------------|------------|-------|
| AVX-512 | 512-bit | 16 × f32 | Future optimization possible |
| AVX2 | 256-bit | 8 × f32 | **Currently optimized for** |
| NEON (ARM) | 128-bit | 4 × f32 native, 8 × f32 efficient | Works well |
| SSE | 128-bit | 4 × f32 | Fallback |

### Memory Access Pattern

**Before (Scalar)**:
```
Test Point 1:
  Load neighbor[0] → Compare → Load neighbor[1] → Compare → ...
  (Cache inefficient: scattered loads)
```

**After (SIMD)**:
```
Test Point 1:
  Load neighbors[0-7] together → Compare all 8 simultaneously
  (Cache efficient: contiguous loads, better prefetching)
```

### Optimization Breakdown

| Optimization | Contribution |
|--------------|--------------|
| SIMD parallelism (8-wide) | ~6-7x |
| Better cache utilization | ~1.2-1.5x |
| Early exit on collision | Variable (depends on density) |
| **Total Expected** | **~7-10x for large proteins** |

### Benchmarking Guide

To measure actual performance:

```bash
# 1. Build optimized version
zig build -Doptimize=ReleaseFast

# 2. Download test protein (e.g., 1UBQ - 76 residues)
wget https://files.rcsb.org/download/1UBQ.pdb

# 3. Benchmark
hyperfine './zig-out/bin/dssp-zig 1UBQ.pdb'

# 4. Profile with perf (Linux)
perf stat -e cycles,instructions,cache-misses ./zig-out/bin/dssp-zig 1UBQ.pdb

# 5. Check SIMD usage
perf record -e cpu-cycles ./zig-out/bin/dssp-zig 1UBQ.pdb
perf annotate calculateAtomSurfaceSimd
```

### Future Optimizations

1. **Adaptive batch size**: Use 16-wide on AVX-512
2. **Prefetching**: `__builtin_prefetch()` for next batch
3. **Loop unrolling**: Process 2 batches per iteration
4. **SIMD for remainder**: Use 4-wide SIMD for remainder < 8
5. **Parallel test points**: Process multiple test points in parallel

### Current Implementation Status

✅ **Completed**:
- 8-wide SIMD batch processing
- Compile-time CPU feature detection
- Early exit on collision
- Scalar fallback for remainder
- Comprehensive test coverage

⏳ **Future Work**:
- Adaptive batch sizing (AVX-512 support)
- Prefetching optimization
- Multi-threading for test points
- Profile-guided optimization

### References

- Implementation: `/Users/nagaet/dssp-zig/src/accessibility.zig` (lines 119-177)
- SIMD utilities: `/Users/nagaet/dssp-zig/src/simd.zig`
- Tests: `/Users/nagaet/dssp-zig/src/accessibility.zig` (lines 463-514)
- Documentation: `SIMD_IMPLEMENTATION.md`
