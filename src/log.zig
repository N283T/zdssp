//! Thread-safe logging for stderr output.
//!
//! Uses std.debug.lockStderrWriter for serialization and FixedBufferStream
//! for atomic output, preventing interleaved output from parallel threads.
//!
//! Two log levels:
//! - `info`: suppressed by quiet mode (progress, summaries)
//! - `err`: always prints (errors, warnings)

const std = @import("std");

var quiet = std.atomic.Value(bool).init(false);

/// Set quiet mode. When true, `info()` calls are suppressed.
/// Must be called before spawning worker threads for deterministic behavior.
pub fn setQuiet(q: bool) void {
    quiet.store(q, .monotonic);
}

/// Thread-safe informational output to stderr. Suppressed by quiet mode.
pub fn info(comptime fmt: []const u8, args: anytype) void {
    if (quiet.load(.monotonic)) return;
    write(fmt, args);
}

/// Thread-safe error/warning output to stderr. Always prints regardless of quiet mode.
pub fn err(comptime fmt: []const u8, args: anytype) void {
    write(fmt, args);
}

/// Thread-safe write to stderr using FixedBufferStream for atomic output.
/// On format overflow, writes the truncated buffer rather than discarding it.
fn write(comptime fmt: []const u8, args: anytype) void {
    var buf: [4096]u8 = undefined;
    var fbs = std.io.fixedBufferStream(&buf);
    nosuspend fbs.writer().print(fmt, args) catch {
        // Format overflow: write what we have (truncated)
    };
    const written = fbs.getWritten();
    if (written.len == 0) return;

    var wbuf: [0]u8 = undefined;
    const w = std.debug.lockStderrWriter(&wbuf);
    defer std.debug.unlockStderrWriter();
    nosuspend w.writeAll(written) catch return;
}

// ============================================================================
// Tests
// ============================================================================

test "setQuiet controls info suppression" {
    setQuiet(true);
    info("this should be suppressed\n", .{});
    setQuiet(false);
    info("", .{}); // should not crash
}

test "err always outputs regardless of quiet" {
    setQuiet(true);
    err("", .{}); // should not crash even in quiet mode
    setQuiet(false);
}
