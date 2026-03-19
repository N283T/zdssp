//! Thread-safe logging for stderr output.
//!
//! Provides mutex-guarded write functions to prevent interleaved output
//! from parallel worker threads and progress monitors.
//!
//! Two log levels:
//! - `info`: suppressed by quiet mode (progress, summaries)
//! - `err`: always prints (errors, warnings)

const std = @import("std");

var quiet: bool = false;
var mutex: std.Thread.Mutex = .{};

/// Set quiet mode. When true, `info()` calls are suppressed.
pub fn setQuiet(q: bool) void {
    quiet = q;
}

/// Thread-safe informational output to stderr. Suppressed by quiet mode.
pub fn info(comptime fmt: []const u8, args: anytype) void {
    if (quiet) return;
    write(fmt, args);
}

/// Thread-safe error/warning output to stderr. Always prints regardless of quiet mode.
pub fn err(comptime fmt: []const u8, args: anytype) void {
    write(fmt, args);
}

/// Mutex-guarded write to stderr using FixedBufferStream for atomic output.
fn write(comptime fmt: []const u8, args: anytype) void {
    var buf: [4096]u8 = undefined;
    var fbs = std.io.fixedBufferStream(&buf);
    nosuspend fbs.writer().print(fmt, args) catch return;

    mutex.lock();
    defer mutex.unlock();

    // Use lockStderrWriter for thread-safe stderr access
    var wbuf: [0]u8 = undefined;
    const w = std.debug.lockStderrWriter(&wbuf);
    defer std.debug.unlockStderrWriter();
    nosuspend w.writeAll(fbs.getWritten()) catch return;
}

// ============================================================================
// Tests
// ============================================================================

test "setQuiet controls info suppression" {
    // Verify setQuiet does not crash and state is toggled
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
