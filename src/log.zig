//! Thread-safe logging for stderr output.
//!
//! Uses `std.debug.lockStderr` for serialization and `std.Io.Writer.fixed`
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

/// Thread-safe write to stderr using a fixed Writer for atomic output.
/// On format overflow, writes the truncated buffer rather than discarding it.
fn write(comptime fmt: []const u8, args: anytype) void {
    var buf: [4096]u8 = undefined;
    var fw = std.Io.Writer.fixed(&buf);
    nosuspend fw.print(fmt, args) catch {
        // Format overflow: write what we have (truncated)
    };
    const written = fw.buffered();
    if (written.len == 0) return;

    var wbuf: [0]u8 = undefined;
    const stderr = std.debug.lockStderr(&wbuf);
    defer std.debug.unlockStderr();
    nosuspend stderr.file_writer.interface.writeAll(written) catch {
        // stderr is unwritable (broken pipe, closed fd, redirected to a dead
        // process). A logger that can never speak again is just dead weight,
        // so exit cleanly rather than continue silently for the lifetime of
        // the process. Mirrors the conventional Unix SIGPIPE behavior of
        // exiting with a non-zero status when downstream consumers vanish.
        std.process.exit(1);
    };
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
