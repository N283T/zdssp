# Phase 3: Compression Support (.gz)

## Goal

Add support for reading gzip-compressed PDB and mmCIF files (.pdb.gz, .cif.gz).

## Tasks

- [x] Research Zig gzip decompression options
  - Used std.compress.flate with .gzip container
  - Zig 0.15 I/O API changes required adapter pattern
- [x] Implement gzip detection
  - Check magic bytes (0x1f 0x8b) at file start
  - Also check file extension (.gz)
- [x] Add decompression layer
  - Created src/gzip.zig module
  - readFileMaybeCompressed() handles both compressed and uncompressed files
- [x] Update file format detection
  - Detect format after stripping .gz extension
  - Support .pdb.gz and .cif.gz extensions
- [x] Update batch processing
  - Include .gz files in directory scan
  - Handle mixed compressed/uncompressed files
- [x] Update Python bindings
  - Python wrapper uses CLI, so automatic support via dssp_zig binary
- [x] Add tests
  - Unit tests in gzip.zig
  - Integration tested with 1CRN.cif.gz
  - Updated detectFormat tests in batch.zig
- [x] Update documentation
  - Document compression support in README features
  - Add examples for .gz files

## Implementation Notes

Used `std.compress.flate` with `.gzip` container. Zig 0.15.2 has a new I/O API
that required using `adaptToNewApi()` to convert GenericReader to Io.Reader.

```zig
var fbs = std.io.fixedBufferStream(compressed);
const generic_reader = fbs.reader();
var adapter = generic_reader.adaptToNewApi(&read_buf);
var decompressor = flate.Decompress.init(&adapter.new_interface, .gzip, &window_buf);
const decompressed = try decompressor.reader.allocRemaining(allocator, limit);
```

## Notes

- Memory usage: Files are fully decompressed to memory before parsing
- PDB archive uses .gz format extensively, so this is practical

---
- [x] **DONE** - Phase complete
