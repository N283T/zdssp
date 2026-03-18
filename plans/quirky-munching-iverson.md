# Fix FileTooBig Error for Large JSON Files

## Problem

Benchmark fails with `error.FileTooBig` for 8 files that exceed the 100MB limit:
- `9fqr.json` - 204MB (largest)
- `9mjn.json` - 181MB
- `8glv.json` - 179MB
- `8ckb.json` - 177MB
- `9e5c.json` - 176MB
- `8j07.json` - 142MB
- `7y7a.json` - 103MB
- `3j3q.json` - 108MB

## Root Cause

`MAX_FILE_SIZE` is set to 100MB in two locations:
- `src/main.zig:12`
- `src/batch.zig:268`

## Solution

Increase `MAX_FILE_SIZE` from 100MB to **256MB** to handle all current files with headroom.

## Changes

### 1. src/main.zig (line 12)

```zig
// Before
const MAX_FILE_SIZE = 100 * 1024 * 1024;

// After
const MAX_FILE_SIZE = 256 * 1024 * 1024;
```

### 2. src/batch.zig (line 268)

```zig
// Before
const MAX_FILE_SIZE = 100 * 1024 * 1024;

// After
const MAX_FILE_SIZE = 256 * 1024 * 1024;
```

## Verification

1. Build: `zig build -Doptimize=ReleaseFast`
2. Run tests: `zig build test --summary all`
3. Test with one of the large files:
   ```bash
   ./zig-out/bin/dssp-zig benchmarks/inputs/9fqr.json
   ```

---
- [ ] **DONE** - Changes complete and verified
