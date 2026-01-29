# Phase 4: Recursive Directory Scan

## Goal

Add `--recursive` flag to scan subdirectories in batch mode.

## Tasks

- [x] Add `--recursive` / `-r` CLI flag
  - Added to argument parser in main.zig
  - Default: false (current behavior)
- [x] Implement recursive directory walker
  - Created scanDirectoryLevel helper function
  - Respects file filters (--input-format)
  - Handles symlinks (follows them)
- [x] Update batch processing
  - Modified file collection to support recursive mode
  - Maintains relative paths for output organization
- [x] Handle output directory structure
  - Mirrors input directory structure when recursive
  - Creates subdirectories as needed in output
- [x] Update Python bindings
  - Added `recursive` parameter to calculate_batch()
  - Updated glob pattern to find files in subdirectories
- [x] Add tests
  - Added matchesFormat test
  - Added BatchConfig recursive default test
- [x] Update documentation
  - Document --recursive flag in README
  - Add examples for recursive batch processing

## Implementation Notes

Used recursive helper function approach instead of std.fs.walkDir:

```zig
fn scanDirectoryLevel(
    allocator: Allocator,
    base_dir: std.fs.Dir,
    relative_prefix: []const u8,
    format: InputFormat,
    recursive: bool,
    files: *std.ArrayListUnmanaged([]const u8),
) !void
```

This approach:
- Manually descends into subdirectories when recursive=true
- Builds relative paths from base directory
- Maintains format filtering at each level

Output path handling preserves directory structure:
- `input/subdir/file.cif` → `output/subdir/file.dssp.json`
- Creates parent directories automatically with `makePath()`

## Notes

- Symlinks: follows them (entry.kind == .sym_link accepted)
- Hidden files: not filtered (could be added later if needed)
- Maximum depth: no limit (could add --max-depth if needed)

---
- [x] **DONE** - Phase complete
