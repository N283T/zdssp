//! Gzip decompression and file I/O utilities.
//!
//! Uses C zlib (`gzopen`/`gzread`/`gzclose`) for gzip decompression.
//! This works around a Zig 0.15 `std.compress.flate.Decompress` bug
//! that panics on certain valid gzip files (unreachable in Writer.rebase).
//! See: https://github.com/ziglang/zig/issues/25035
//! TODO: revert to native flate when Zig fixes the bug (test with 2oxd.cif.gz)

const std = @import("std");
const builtin = @import("builtin");
const Allocator = std.mem.Allocator;
const c = @cImport(@cInclude("zlib.h"));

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

/// Decompress a gzip file using C zlib. Caller owns the returned slice.
/// Works around Zig 0.15 flate bug (unreachable in Writer.rebase).
/// Reference: zexia/src/cif/parser.zig readGzip()
fn readGzip(allocator: Allocator, path: []const u8) GzipError![]u8 {
    const c_path = allocator.dupeZ(u8, path) catch return error.OutOfMemory;
    defer allocator.free(c_path);

    const gz = c.gzopen(c_path.ptr, "rb") orelse return error.GzipOpenFailed;
    errdefer _ = c.gzclose(gz);

    var buf: std.ArrayListUnmanaged(u8) = .empty;
    errdefer buf.deinit(allocator);

    const chunk_size: usize = 256 * 1024;
    while (true) {
        if (buf.items.len > MAX_DECOMPRESSED_SIZE) return error.GzipReadFailed;
        buf.ensureUnusedCapacity(allocator, chunk_size) catch return error.OutOfMemory;
        const slice = buf.unusedCapacitySlice();
        const read_len: c_uint = @intCast(@min(slice.len, chunk_size));
        const n = c.gzread(gz, slice.ptr, read_len);
        if (n > 0) {
            buf.items.len += @intCast(n);
        } else if (n == 0) {
            break;
        } else {
            return error.GzipReadFailed;
        }
    }

    // gzclose checks CRC — detect corrupt data before returning
    if (c.gzclose(gz) != c.Z_OK) {
        buf.deinit(allocator);
        return error.GzipReadFailed;
    }
    return buf.toOwnedSlice(allocator) catch return error.OutOfMemory;
}

const GzipError = error{ GzipOpenFailed, GzipReadFailed, OutOfMemory };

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

/// Read a file, using mmap for non-compressed and C zlib for gzip.
/// Detects gzip by extension first, then by magic bytes as fallback.
/// Returns MappedFile; caller must call deinit().
pub fn readFileMapped(allocator: Allocator, path: []const u8) !MappedFile {
    // Check if gzip by extension (avoids opening file twice)
    if (hasGzipExtension(path)) {
        const decompressed = try readGzip(allocator, path);
        return MappedFile{
            .data = decompressed,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    }

    // Non-compressed path: open file and check magic bytes as fallback
    const file = try std.fs.cwd().openFile(path, .{});
    defer file.close();

    // Check magic bytes for extensionless gzip files
    var magic: [2]u8 = undefined;
    const bytes_read = file.read(&magic) catch 0;
    if (bytes_read >= 2 and isGzipCompressed(&magic)) {
        // gzopen needs a file path; defer will close this fd, gzopen opens its own
        const decompressed = try readGzip(allocator, path);
        return MappedFile{
            .data = decompressed,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    }

    // Non-compressed: use mmap on POSIX, readAlloc on Windows
    if (comptime is_windows) {
        try file.seekTo(0);
        const data = try file.readToEndAlloc(allocator, MAX_DECOMPRESSED_SIZE);
        return MappedFile{
            .data = data,
            .heap_allocator = allocator,
            .mmap_ptr = null,
            .mmap_len = 0,
        };
    } else {
        const stat = try file.stat();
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
            std.posix.PROT.READ,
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
pub fn readFileMaybeCompressed(allocator: Allocator, path: []const u8) ![]u8 {
    // Check extension first for gzip
    if (hasGzipExtension(path)) {
        return readGzip(allocator, path);
    }

    // Check magic bytes for extensionless gzip files
    const raw_data = try std.fs.cwd().readFileAlloc(allocator, path, MAX_DECOMPRESSED_SIZE);
    errdefer allocator.free(raw_data);

    if (isGzipCompressed(raw_data)) {
        // Has gzip magic but no .gz extension — re-read via C zlib
        // (gzopen requires a file path, cannot decompress from memory buffer)
        allocator.free(raw_data);
        return readGzip(allocator, path);
    }

    return raw_data;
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
