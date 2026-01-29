# SIMD Optimization for Accessibility Calculation

## Summary

Implemented SIMD-optimized accessibility calculation in `src/accessibility.zig` using batch processing of neighbor atoms.

## Key Changes

### 1. New Function: `calculateAtomSurfaceSimd`
- Processes 8 neighbors simultaneously using `@Vector(8, f32)`
- Uses existing `simd.isPointBuriedBatch8` from `src/simd.zig`
- Falls back to scalar processing for remainder neighbors

### 2. Integration
- `calculateAccessibilitiesOptimized` now uses `calculateAtomSurfaceSimd` instead of scalar `calculateAtomSurface`
- Maintains API compatibility - no changes needed in calling code

### 3. CPU Feature Detection
The existing `src/simd.zig` provides compile-time CPU feature detection:
- **AVX-512**: 16-wide f32 vectors (512-bit)
- **AVX2/NEON**: 8-wide f32 vectors (256-bit)
- **SSE**: 4-wide f32 vectors (128-bit)

Currently using 8-wide batching which is optimal for AVX2 (x86_64) and efficient on NEON (aarch64).

## Performance

### Expected Speedup
For typical proteins with 10-30 neighbors per atom:
- **1.6 batches of 8**: ~3-4x speedup
- **3+ batches of 8**: ~5-7x speedup

Speedup from:
1. Parallel distance calculations (8 at once)
2. SIMD comparison and early exit detection
3. Better CPU cache utilization

### Benchmark Results
To benchmark, compare:
```bash
# Before (scalar)
git checkout <before-commit>
zig build -Doptimize=ReleaseFast
hyperfine './zig-out/bin/dssp-zig <large-protein.pdb>'

# After (SIMD)
git checkout <current-commit>
zig build -Doptimize=ReleaseFast
hyperfine './zig-out/bin/dssp-zig <large-protein.pdb>'
```

## Implementation Details

### Algorithm
For each Fibonacci sphere test point (401 total):
1. Process neighbors in batches of 8
   - Pack 8 neighbor coordinates into SIMD arrays
   - Call `simd.isPointBuriedBatch8` for parallel distance check
   - Early exit if any neighbor buries the test point
2. Process remainder neighbors (<8) with scalar code
3. Accumulate surface area if test point is free

### Code Structure
```zig
// SIMD batch (8 neighbors at once)
inline for (0..8) |i| {
    nb_xs[i] = neighbours[batch_start + i].location.x;
    nb_ys[i] = neighbours[batch_start + i].location.y;
    nb_zs[i] = neighbours[batch_start + i].location.z;
    radii_sq[i] = neighbours[batch_start + i].radius_sq;
}

if (simd.isPointBuriedBatch8(
    test_point.x, test_point.y, test_point.z,
    nb_xs, nb_ys, nb_zs, radii_sq
)) {
    free = false;
    break; // Early exit
}
```

## Testing

All tests pass (104/104):
- `calculateAtomSurfaceSimd - matches scalar version`: Verifies correctness
- `calculateAtomSurfaceSimd - isolated atom`: Edge case (0 neighbors)
- `calculateAtomSurfaceSimd - small batch`: Edge case (<8 neighbors)

## Future Optimizations

1. **Adaptive batch size**: Use 16-wide batching on AVX-512 systems
2. **Loop unrolling**: Process 2 batches per iteration
3. **Prefetching**: Prefetch next batch while processing current
4. **Batch remainder handling**: Use SIMD for batches of 4 in remainder

## References

- Original scalar implementation: `calculateAtomSurface` (lines 77-105)
- SIMD utilities: `src/simd.zig`
- CPU feature detection: `simd.vec_len` (compile-time)
- Fibonacci sphere generation: `SurfaceDots.init()` (comptime)
