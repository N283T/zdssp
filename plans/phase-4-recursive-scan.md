# Phase 4: Recursive Directory Scan

## Goal

Add `--recursive` flag to scan subdirectories in batch mode.

## Tasks

- [ ] Add `--recursive` / `-r` CLI flag
  - Add to argument parser
  - Default: false (current behavior)
- [ ] Implement recursive directory walker
  - Use std.fs.walkDir or similar
  - Respect file filters (--input-format)
  - Handle symbolic links appropriately
- [ ] Update batch processing
  - Modify file collection to use walker
  - Maintain relative paths for output organization
- [ ] Handle output directory structure
  - Option 1: Flatten all outputs to single directory
  - Option 2: Mirror input directory structure
  - Consider adding `--flatten` flag
- [ ] Update Python bindings
  - Add `recursive` parameter to calculate_batch()
  - Update BatchResult to include relative paths
- [ ] Add tests
  - Test recursive scan with nested directories
  - Test with symbolic links
  - Test output directory mirroring
- [ ] Update documentation
  - Document --recursive flag
  - Add examples for nested directory structures

## Implementation Notes

```zig
fn collectFilesRecursive(
    allocator: Allocator,
    dir_path: []const u8,
    format_filter: ?Format,
    recursive: bool,
) ![][]const u8 {
    var files = std.ArrayList([]const u8).init(allocator);

    if (recursive) {
        var walker = try std.fs.cwd().openIterableDir(dir_path, .{});
        defer walker.close();

        var it = walker.walk();
        while (try it.next()) |entry| {
            if (entry.kind == .file and matchesFormat(entry.name, format_filter)) {
                try files.append(try allocator.dupe(u8, entry.path));
            }
        }
    } else {
        // Current non-recursive implementation
    }

    return files.toOwnedSlice();
}
```

## Notes

- Symlink handling: follow or skip?
- Hidden files/directories: skip by default?
- Maximum depth limit: consider --max-depth flag

---
- [ ] **DONE** - Phase complete
