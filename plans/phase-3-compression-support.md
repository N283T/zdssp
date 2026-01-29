# Phase 3: Compression Support (.gz)

## Goal

Add support for reading gzip-compressed PDB and mmCIF files (.pdb.gz, .cif.gz).

## Tasks

- [ ] Research Zig gzip decompression options
  - std.compress.gzip (if available)
  - zlib bindings
  - Consider memory-mapped decompression
- [ ] Implement gzip detection
  - Check magic bytes (0x1f 0x8b) at file start
  - Or check file extension (.gz)
- [ ] Add decompression layer
  - Create decompressing reader wrapper
  - Integrate with existing file reading
- [ ] Update file format detection
  - Detect format after decompression
  - Support .pdb.gz and .cif.gz extensions
- [ ] Update batch processing
  - Include .gz files in directory scan
  - Handle mixed compressed/uncompressed files
- [ ] Update Python bindings
  - Support compressed files in calculate_from_file()
  - Support compressed data in calculate()
- [ ] Add tests
  - Test decompression of .pdb.gz
  - Test decompression of .cif.gz
  - Test batch with mixed files
- [ ] Update documentation
  - Document compression support in README
  - Add examples

## Implementation Notes

Zig has `std.compress.zlib` but may need to use the built-in deflate:

```zig
const std = @import("std");
const gzip = std.compress.gzip;

fn readGzipFile(allocator: Allocator, path: []const u8) ![]u8 {
    const file = try std.fs.cwd().openFile(path, .{});
    defer file.close();

    var decompressor = try gzip.decompressor(file.reader());
    return decompressor.reader().readAllAlloc(allocator, max_size);
}
```

## Notes

- Memory usage: decompress to memory vs streaming
- Large files: consider streaming decompression
- PDB archive uses .gz format extensively

---
- [ ] **DONE** - Phase complete
