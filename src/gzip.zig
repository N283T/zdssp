//! Gzip decompression and file I/O utilities.
//!
//! Uses Zig 0.16's `std.compress.flate.Decompress` for native gzip handling.
//! The 0.15 panic in `flate.Decompress.rebase` (ziglang/zig#25035) was fixed
//! upstream, so the previous C zlib workaround is no longer needed.

const std = @import("std");
const builtin = @import("builtin");
const Allocator = std.mem.Allocator;

const is_windows = builtin.os.tag == .windows;

/// Maximum decompressed file size (256 MB)
const MAX_DECOMPRESSED_SIZE = 256 * 1024 * 1024;

/// Gzip magic bytes
const GZIP_MAGIC: [2]u8 = .{ 0x1f, 0x8b };

/// Check if data starts with gzip magic bytes
pub fn isGzipCompressed(data: []const u8) bool {
    return data.len >= 2 and data[0] == GZIP_MAGIC[0] and data[1] == GZIP_MAGIC[1];
}

/// Check if file path ends with .gz extension (case-insensitive)
pub fn hasGzipExtension(path: []const u8) bool {
    if (path.len < 3) return false;
    const ext = path[path.len - 3 ..];
    return std.ascii.eqlIgnoreCase(ext, ".gz");
}

/// Decompress raw gzip bytes into an allocated buffer using the native flate decoder.
/// Caller owns the returned slice.
///
/// Memory bound: enforces `MAX_DECOMPRESSED_SIZE` *during* streaming so a
/// gzip bomb (high compression ratio) cannot allocate beyond the cap before
/// the check fires. The trick is to ask the reader for one extra byte over
/// the cap; if any payload is delivered past `MAX_DECOMPRESSED_SIZE` the
/// stream is rejected before further allocation.
fn decompressGzip(allocator: Allocator, compressed: []const u8) ![]u8 {
    var input_reader = std.Io.Reader.fixed(compressed);
    var window: [std.compress.flate.max_window_len]u8 = undefined;
    var decompress = std.compress.flate.Decompress.init(&input_reader, .gzip, &window);

    var out: std.Io.Writer.Allocating = .init(allocator);
    errdefer out.deinit();

    while (true) {
        const written_so_far = out.written().len;
        if (written_so_far > MAX_DECOMPRESSED_SIZE) return error.GzipReadFailed;
        // `+1` lets us detect the case where the stream produces *exactly*
        // `MAX_DECOMPRESSED_SIZE + 1` bytes (or more) without first
        // allocating an extra full chunk. We deliberately do not break on
        // `n == 0` (header/footer parsing legitimately yields zero payload
        // bytes per call); only `EndOfStream` terminates the loop, which
        // fires after the gzip footer (CRC/ISIZE) is consumed.
        const remaining = MAX_DECOMPRESSED_SIZE + 1 - written_so_far;
        _ = decompress.reader.stream(&out.writer, .limited(remaining)) catch |err| switch (err) {
            error.EndOfStream => break,
            // `Allocating` writer only fails when the backing allocator OOMs,
            // so `WriteFailed` here means we ran out of memory.
            error.WriteFailed => return error.OutOfMemory,
            // `flate.Decompress` stashes the actual diagnostic (truncated
            // stream, malformed header, invalid Huffman tree, etc.) in
            // `decompress.err` and returns the generic `error.ReadFailed`.
            // Surface the real error so callers (and `--quiet` batch
            // summaries) can tell a corrupt file from an unrelated I/O
            // failure.
            error.ReadFailed => {
                if (decompress.err) |gz_err| return gz_err;
                return err;
            },
        };
    }
    if (out.written().len > MAX_DECOMPRESSED_SIZE) return error.GzipReadFailed;

    // `flate.Decompress` reads the gzip footer (CRC32, ISIZE) but does NOT
    // verify it against the decoded payload — the comparison is the caller's
    // job. Verifying here means a corrupted `.cif.gz` reports as a real
    // checksum error rather than silently producing garbage that downstream
    // parsers later misdiagnose as a malformed mmCIF.
    switch (decompress.container_metadata) {
        .gzip => |gz| {
            var crc: std.hash.Crc32 = .init();
            crc.update(out.written());
            if (crc.final() != gz.crc) return error.WrongGzipChecksum;
            if (@as(u32, @truncate(out.written().len)) != gz.count) return error.WrongGzipSize;
        },
        .zlib, .raw => {},
    }

    return out.toOwnedSlice();
}

/// A read-only file region backed by mmap (POSIX) or heap allocation (Windows/gzip).
///
/// For non-compressed files on POSIX, uses zero-copy mmap for reduced memory overhead.
/// For compressed files or Windows, uses heap-allocated decompressed/read data.
pub const MappedFile = struct {
    data: []const u8,
    /// Non-null only when data is heap-allocated (gzip or Windows fallback)
    heap_allocator: ?Allocator,
    /// Non-null only when data is mmap'd (POSIX, non-compressed)
    mmap_ptr: ?[*]align(std.heap.page_size_min) const u8,
    mmap_len: usize,

    pub fn deinit(self: MappedFile) void {
        if (self.heap_allocator) |alloc| {
            alloc.free(self.data);
        } else if (self.mmap_ptr) |ptr| {
            if (self.mmap_len > 0) {
                std.posix.munmap(@as([*]align(std.heap.page_size_min) u8, @ptrCast(@constCast(ptr)))[0..self.mmap_len]);
            }
        }
    }
};

/// Read a file, using mmap for non-compressed and native flate for gzip.
/// Detects gzip by extension first, then by a 2-byte magic sniff (so
/// extensionless gzip files still work). Returns MappedFile; caller must
/// call deinit().
pub fn readFileMapped(allocator: Allocator, io: std.Io, path: []const u8) !MappedFile {
    // Gzip path: read & decompress.
    if (hasGzipExtension(path)) {
        const raw = try std.Io.Dir.cwd().readFileAlloc(io, path, allocator, .limited(MAX_DECOMPRESSED_SIZE));
        defer allocator.free(raw);
        const decompressed = try decompressGzip(allocator, raw);
        return MappedFile{
            .data = decompressed,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    }

    const file = try std.Io.Dir.cwd().openFile(io, path, .{});
    var keep_open = false;
    defer if (!keep_open) file.close(io);

    // Magic-byte sniff for extensionless gzip files. We only need 2 bytes;
    // do not pull the entire file into memory before the check.
    var magic: [2]u8 = undefined;
    const sniffed = file.readPositionalAll(io, &magic, 0) catch 0;
    if (sniffed >= 2 and isGzipCompressed(&magic)) {
        const raw = try std.Io.Dir.cwd().readFileAlloc(io, path, allocator, .limited(MAX_DECOMPRESSED_SIZE));
        defer allocator.free(raw);
        const decompressed = try decompressGzip(allocator, raw);
        return MappedFile{
            .data = decompressed,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    }

    // Non-compressed: zero-copy mmap on POSIX, heap read on Windows.
    if (comptime is_windows) {
        const raw = try std.Io.Dir.cwd().readFileAlloc(io, path, allocator, .limited(MAX_DECOMPRESSED_SIZE));
        return MappedFile{
            .data = raw,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    } else {
        const stat = try file.stat(io);
        const size: usize = std.math.cast(usize, stat.size) orelse return error.FileTooBig;
        if (size == 0) {
            return MappedFile{
                .data = "",
                .heap_allocator = null,
                .mmap_ptr = null,
                .mmap_len = 0,
            };
        }
        const mapped = try std.posix.mmap(
            null,
            size,
            .{ .READ = true },
            .{ .TYPE = .PRIVATE },
            file.handle,
            0,
        );
        // mmap holds a reference to the underlying file via the kernel; the
        // fd itself can be closed safely once the mapping is established.
        // Returning here closes via defer, which is fine.
        keep_open = false;
        return MappedFile{
            .data = mapped,
            .heap_allocator = null,
            .mmap_ptr = mapped.ptr,
            .mmap_len = size,
        };
    }
}

/// Read a file and decompress if it's gzip compressed.
/// Detects gzip by extension first, then by magic bytes as fallback.
/// Returns heap-allocated data. Caller owns the returned memory.
pub fn readFileMaybeCompressed(allocator: Allocator, io: std.Io, path: []const u8) ![]u8 {
    const raw = try std.Io.Dir.cwd().readFileAlloc(io, path, allocator, .limited(MAX_DECOMPRESSED_SIZE));

    if (hasGzipExtension(path) or isGzipCompressed(raw)) {
        defer allocator.free(raw);
        return decompressGzip(allocator, raw);
    }

    return raw;
}

/// Get the base filename without .gz extension if present.
/// For example: "file.pdb.gz" -> "file.pdb", "file.cif" -> "file.cif"
pub fn stripGzExtension(path: []const u8) []const u8 {
    if (hasGzipExtension(path)) {
        return path[0 .. path.len - 3];
    }
    return path;
}

test "isGzipCompressed" {
    const testing = std.testing;

    // Gzip magic bytes
    try testing.expect(isGzipCompressed(&[_]u8{ 0x1f, 0x8b, 0x08, 0x00 }));

    // Not gzip
    try testing.expect(!isGzipCompressed(&[_]u8{ 0x00, 0x00, 0x00, 0x00 }));
    try testing.expect(!isGzipCompressed(&[_]u8{ 0x1f })); // Too short
    try testing.expect(!isGzipCompressed(&[_]u8{})); // Empty
}

test "hasGzipExtension" {
    const testing = std.testing;

    try testing.expect(hasGzipExtension("file.pdb.gz"));
    try testing.expect(hasGzipExtension("file.cif.gz"));
    try testing.expect(hasGzipExtension(".gz"));
    try testing.expect(hasGzipExtension("file.pdb.GZ")); // Case-insensitive
    try testing.expect(hasGzipExtension("file.cif.Gz")); // Mixed case

    try testing.expect(!hasGzipExtension("file.pdb"));
    try testing.expect(!hasGzipExtension("file.gz.bak"));
    try testing.expect(!hasGzipExtension(""));
    try testing.expect(!hasGzipExtension("gz")); // Too short
}

test "stripGzExtension" {
    const testing = std.testing;

    try testing.expectEqualStrings("file.pdb", stripGzExtension("file.pdb.gz"));
    try testing.expectEqualStrings("file.cif", stripGzExtension("file.cif.gz"));
    try testing.expectEqualStrings("file.pdb", stripGzExtension("file.pdb"));
}

// Build a minimal valid gzip envelope around `payload` for round-trip tests
// without needing an external compressor. Returns a heap slice owned by the
// caller. Uses a single uncompressed (BTYPE=00) deflate block, which keeps the
// helper trivial and lets us exercise the full Decompress state machine end
// to end.
fn buildUncompressedGzip(allocator: Allocator, payload: []const u8) ![]u8 {
    std.debug.assert(payload.len <= 0xFFFF);

    var out: std.Io.Writer.Allocating = .init(allocator);
    errdefer out.deinit();
    const w = &out.writer;

    // gzip header (RFC 1952): magic, deflate method, no flags, mtime=0,
    // xfl=0, OS=ff (unknown).
    try w.writeAll(&[_]u8{ 0x1f, 0x8b, 0x08, 0x00, 0, 0, 0, 0, 0, 0xff });

    // Single stored deflate block: BFINAL=1, BTYPE=00, then LEN/NLEN, then
    // raw payload bytes.
    try w.writeByte(0x01);
    const len: u16 = @intCast(payload.len);
    try w.writeInt(u16, len, .little);
    try w.writeInt(u16, ~len, .little);
    try w.writeAll(payload);

    // gzip footer: CRC32 of payload, ISIZE = payload length mod 2^32.
    var crc: std.hash.Crc32 = .init();
    crc.update(payload);
    try w.writeInt(u32, crc.final(), .little);
    try w.writeInt(u32, @intCast(payload.len), .little);

    return out.toOwnedSlice();
}

test "decompressGzip round-trip on small payload" {
    const allocator = std.testing.allocator;
    const payload = "Hello, zdssp gzip round-trip! \n_atom_site.dssp_ss\n";

    const compressed = try buildUncompressedGzip(allocator, payload);
    defer allocator.free(compressed);

    try std.testing.expect(isGzipCompressed(compressed));

    const decompressed = try decompressGzip(allocator, compressed);
    defer allocator.free(decompressed);

    try std.testing.expectEqualStrings(payload, decompressed);
}

test "decompressGzip rejects corrupted CRC" {
    const allocator = std.testing.allocator;
    const payload = "corrupt me";

    const compressed = try buildUncompressedGzip(allocator, payload);
    defer allocator.free(compressed);

    // Last 8 bytes are CRC32 (4) + ISIZE (4). Flip a CRC bit.
    compressed[compressed.len - 8] ^= 0xff;

    const result = decompressGzip(allocator, compressed);
    try std.testing.expectError(error.WrongGzipChecksum, result);
}
