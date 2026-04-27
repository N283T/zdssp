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
fn decompressGzip(allocator: Allocator, compressed: []const u8) ![]u8 {
    var input_reader = std.Io.Reader.fixed(compressed);
    var window: [std.compress.flate.max_window_len]u8 = undefined;
    var decompress = std.compress.flate.Decompress.init(&input_reader, .gzip, &window);

    var out: std.Io.Writer.Allocating = .init(allocator);
    errdefer out.deinit();

    _ = decompress.reader.streamRemaining(&out.writer) catch |err| switch (err) {
        error.WriteFailed => return error.OutOfMemory,
        else => return err,
    };
    if (out.written().len > MAX_DECOMPRESSED_SIZE) return error.GzipReadFailed;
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
/// Detects gzip by extension first, then by magic bytes as fallback.
/// Returns MappedFile; caller must call deinit().
pub fn readFileMapped(allocator: Allocator, io: std.Io, path: []const u8) !MappedFile {
    // Read whole file as bytes (gzip path needs the buffer; non-gzip path on
    // POSIX falls through to mmap below).
    const raw = std.Io.Dir.cwd().readFileAlloc(io, path, allocator, .limited(MAX_DECOMPRESSED_SIZE)) catch |err| return err;

    if (hasGzipExtension(path) or isGzipCompressed(raw)) {
        defer allocator.free(raw);
        const decompressed = try decompressGzip(allocator, raw);
        return MappedFile{
            .data = decompressed,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    }

    // Non-compressed: prefer mmap on POSIX for zero-copy.
    if (comptime is_windows) {
        return MappedFile{
            .data = raw,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    } else {
        // We already paid the read cost; for non-compressed POSIX we still
        // mmap to keep the existing zero-copy property for downstream parsers.
        defer allocator.free(raw);
        const file = try std.Io.Dir.cwd().openFile(io, path, .{});
        defer file.close(io);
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
