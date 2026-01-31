# dssp-zig

Zig implementation of the DSSP algorithm for protein secondary structure assignment.

## Build & Test

```bash
# Build
zig build

# Build optimized
zig build -Doptimize=ReleaseFast

# Run tests
zig build test --summary all
```

## Benchmarks

### Warning: Large Dataset

The `benchmarks/inputs/` directory contains **~240,000 JSON structure files**.

**DO NOT:**
- Run `ls benchmarks/inputs/*.json` (argument list too long)
- Pass all files to comparison scripts at once

**DO:**
- Use `find` with `head` to limit files:
  ```bash
  find benchmarks/inputs -name "*.json" | head -100 > /tmp/test_files.txt
  cat /tmp/test_files.txt | xargs ./benchmarks/scripts/compare.py -w 8
  ```
- Test on 100-1000 files first, then scale up if needed

### Comparison with mkdssp

```bash
# Compare specific files
./benchmarks/scripts/compare.py benchmarks/inputs/1abc.json -v

# Compare multiple files
find benchmarks/inputs -name "*.json" | head -100 | xargs ./benchmarks/scripts/compare.py -w 8
```

## Project Structure

- `src/` - Main library source code
- `benchmarks/` - Benchmark scripts and test data
  - `inputs/` - JSON structure files (~240k files)
  - `scripts/` - Python comparison tools
- `plans/` - Implementation plans and notes
