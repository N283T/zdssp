const std = @import("std");
const zdssp_mod = @import("zdssp");
const types = zdssp_mod.types;
const hbond = zdssp_mod.hbond;
const accessibility = zdssp_mod.accessibility;
const neighbor_list = zdssp_mod.neighbor_list;

const Vec3f32 = types.Vec3f32;
const Residue = zdssp_mod.Residue;

// ---------------------------------------------------------------------------
// Synthetic protein data generation
// ---------------------------------------------------------------------------

/// Generate a synthetic linear protein with N residues.
/// Residues are placed along a helix-like path to simulate
/// realistic inter-residue distances.
fn generateResidues(allocator: std.mem.Allocator, n: usize) ![]Residue {
    const residues = try allocator.alloc(Residue, n);
    for (residues, 0..) |*res, i| {
        const fi: f32 = @floatFromInt(i);
        // Helical placement: 3.8 Å rise per residue, 100° rotation
        const angle = fi * 1.745; // ~100 degrees in radians
        const rise = fi * 3.8;

        res.* = Residue{
            .n = Vec3f32{
                .x = 2.3 * @cos(angle) - 0.5,
                .y = 2.3 * @sin(angle) - 0.5,
                .z = rise - 1.0,
            },
            .ca = Vec3f32{
                .x = 2.3 * @cos(angle),
                .y = 2.3 * @sin(angle),
                .z = rise,
            },
            .c = Vec3f32{
                .x = 2.3 * @cos(angle) + 0.5,
                .y = 2.3 * @sin(angle) + 0.5,
                .z = rise + 0.5,
            },
            .o = Vec3f32{
                .x = 2.3 * @cos(angle) + 0.5,
                .y = 2.3 * @sin(angle) + 1.2,
                .z = rise + 0.5,
            },
            .h = Vec3f32{
                .x = 2.3 * @cos(angle) - 0.5,
                .y = 2.3 * @sin(angle) - 0.5,
                .z = rise - 1.5,
            },
            .complete = true,
            .residue_type = .ala,
            .seq_id = @intCast(i + 1),
            .number = @intCast(i),
        };
    }
    return residues;
}

// ---------------------------------------------------------------------------
// Timing utilities
// ---------------------------------------------------------------------------

fn formatDuration(ns: u64) struct { value: f64, unit: []const u8 } {
    if (ns < 1_000) {
        return .{ .value = @floatFromInt(ns), .unit = "ns" };
    } else if (ns < 1_000_000) {
        return .{ .value = @as(f64, @floatFromInt(ns)) / 1_000.0, .unit = "µs" };
    } else if (ns < 1_000_000_000) {
        return .{ .value = @as(f64, @floatFromInt(ns)) / 1_000_000.0, .unit = "ms" };
    } else {
        return .{ .value = @as(f64, @floatFromInt(ns)) / 1_000_000_000.0, .unit = "s" };
    }
}

fn runBenchmark(io: std.Io, comptime name: []const u8, comptime func: anytype, args: anytype, iterations: usize) u64 {
    // Warmup
    for (0..@min(3, iterations)) |_| {
        const result = @call(.auto, func, args);
        doNotOptimize(result);
    }

    const start = std.Io.Timestamp.now(io, .awake);
    for (0..iterations) |_| {
        const result = @call(.auto, func, args);
        doNotOptimize(result);
    }
    const elapsed: u64 = @intCast(start.untilNow(io, .awake).nanoseconds);

    const per_iter = elapsed / iterations;
    const d = formatDuration(per_iter);
    std.debug.print("  {s:<45} {d:>8.1} {s}/iter  ({d} iterations)\n", .{ name, d.value, d.unit, iterations });

    return per_iter;
}

fn doNotOptimize(val: anytype) void {
    const T = @TypeOf(val);
    if (T == void) return;
    // Use a volatile store to prevent optimizing away
    var sink: T = val;
    _ = &sink;
}

// ---------------------------------------------------------------------------
// Benchmark functions
// ---------------------------------------------------------------------------

fn benchFindNearPairsBruteForce(residues: []const Residue, allocator: std.mem.Allocator) void {
    const pairs = hbond.findNearPairs(residues, allocator) catch return;
    allocator.free(pairs);
}

fn benchFindNearPairsOptimized(residues: []const Residue, allocator: std.mem.Allocator) void {
    const pairs = hbond.findNearPairsOptimized(residues, allocator) catch return;
    allocator.free(pairs);
}

fn benchAccessibility(residues: []Residue, allocator: std.mem.Allocator) void {
    accessibility.calculateAccessibilities(residues, allocator) catch return;
}

fn benchAccessibilityOptimized(residues: []Residue, allocator: std.mem.Allocator) void {
    accessibility.calculateAccessibilitiesOptimized(residues, allocator) catch return;
}

fn benchHBondEnergies(residues: []Residue, pairs: [][2]u32) void {
    // Reset H-bond data
    for (residues) |*res| {
        res.hbond_donor = .{ .{}, .{} };
        res.hbond_acceptor = .{ .{}, .{} };
    }
    hbond.calculateHBondEnergies(residues, pairs);
}

// ---------------------------------------------------------------------------
// Main benchmark runner
// ---------------------------------------------------------------------------

pub fn main(init: std.process.Init) !void {
    const allocator = init.gpa;
    const io = init.io;

    const sizes = [_]usize{ 50, 100, 500, 1000 };

    std.debug.print("\n", .{});
    std.debug.print("═══════════════════════════════════════════════════════════════════\n", .{});
    std.debug.print("  zdssp Benchmark Suite\n", .{});
    std.debug.print("═══════════════════════════════════════════════════════════════════\n", .{});

    for (sizes) |n| {
        std.debug.print("\n── {d} residues ──────────────────────────────────────────────────\n", .{n});

        const residues = try generateResidues(allocator, n);
        defer allocator.free(residues);

        // Determine iteration counts based on size
        const near_pair_iters: usize = if (n <= 100) 100 else if (n <= 500) 10 else 3;
        const acc_iters: usize = if (n <= 100) 20 else if (n <= 500) 3 else 1;

        // Near pair finding
        const brute_ns = runBenchmark(
            io,
            "findNearPairs (brute force O(N²))",
            benchFindNearPairsBruteForce,
            .{ residues, allocator },
            near_pair_iters,
        );

        const grid_ns = runBenchmark(
            io,
            "findNearPairs (spatial hash grid)",
            benchFindNearPairsOptimized,
            .{ residues, allocator },
            near_pair_iters,
        );

        if (brute_ns > 0 and grid_ns > 0) {
            const speedup = @as(f64, @floatFromInt(brute_ns)) / @as(f64, @floatFromInt(grid_ns));
            std.debug.print("  → Spatial hash grid speedup: {d:.1}x\n", .{speedup});
        }

        // Find pairs for H-bond benchmark
        const pairs = try hbond.findNearPairsOptimized(residues, allocator);
        defer allocator.free(pairs);

        std.debug.print("  (found {d} near pairs)\n", .{pairs.len});

        // H-bond energy calculation
        _ = runBenchmark(
            io,
            "calculateHBondEnergies",
            benchHBondEnergies,
            .{ residues, pairs },
            near_pair_iters * 2,
        );

        // Accessibility
        // Make a copy for each bench to avoid accumulated state issues
        const residues_copy1 = try allocator.alloc(Residue, n);
        defer allocator.free(residues_copy1);
        @memcpy(residues_copy1, residues);

        const residues_copy2 = try allocator.alloc(Residue, n);
        defer allocator.free(residues_copy2);
        @memcpy(residues_copy2, residues);

        const acc_brute_ns = runBenchmark(
            io,
            "calculateAccessibilities (brute force)",
            benchAccessibility,
            .{ residues_copy1, allocator },
            acc_iters,
        );

        const acc_grid_ns = runBenchmark(
            io,
            "calculateAccessibilities (spatial hash grid)",
            benchAccessibilityOptimized,
            .{ residues_copy2, allocator },
            acc_iters,
        );

        if (acc_brute_ns > 0 and acc_grid_ns > 0) {
            const speedup = @as(f64, @floatFromInt(acc_brute_ns)) / @as(f64, @floatFromInt(acc_grid_ns));
            std.debug.print("  → Accessibility grid speedup: {d:.1}x\n", .{speedup});
        }

        // Throughput
        const total_ns = grid_ns + acc_grid_ns;
        if (total_ns > 0) {
            const throughput = @as(f64, @floatFromInt(n)) / (@as(f64, @floatFromInt(total_ns)) / 1_000_000_000.0);
            std.debug.print("  → Throughput (optimized): {d:.0} residues/sec\n", .{throughput});
        }
    }

    std.debug.print("\n═══════════════════════════════════════════════════════════════════\n", .{});
    std.debug.print("  Benchmark complete.\n", .{});
    std.debug.print("═══════════════════════════════════════════════════════════════════\n\n", .{});
}
