const std = @import("std");
const Allocator = std.mem.Allocator;

// ---------------------------------------------------------------------------
// Simple thread pool for parallel work distribution
// Pattern from freesasa-zig
// ---------------------------------------------------------------------------

/// A simple thread pool for parallel work distribution.
/// Designed for batch processing where all tasks are known upfront.
pub fn ThreadPool(comptime Context: type, comptime Result: type) type {
    return struct {
        const Self = @This();

        /// Work function type: fn(context: Context, chunk_start: usize, chunk_end: usize) Result
        pub const WorkFn = *const fn (Context, usize, usize) Result;

        allocator: Allocator,
        threads: []std.Thread,
        results: []Result,
        work_fn: WorkFn,
        context: Context,
        total_items: usize,
        chunk_size: usize,
        next_chunk: std.atomic.Value(usize),
        total_chunks: usize,

        /// Initialize thread pool with specified number of worker threads.
        pub fn init(
            allocator: Allocator,
            n_threads: usize,
            work_fn: WorkFn,
            context: Context,
            total_items: usize,
            chunk_size: usize,
        ) !Self {
            if (chunk_size == 0) return error.InvalidChunkSize;
            if (n_threads == 0) return error.InvalidThreadCount;

            const cpu_count = try std.Thread.getCpuCount();
            const actual_threads = @min(n_threads, cpu_count);
            const total_chunks = (total_items + chunk_size - 1) / chunk_size;

            const threads = try allocator.alloc(std.Thread, actual_threads);
            errdefer allocator.free(threads);

            const results = try allocator.alloc(Result, total_chunks);
            errdefer allocator.free(results);

            return Self{
                .allocator = allocator,
                .threads = threads,
                .results = results,
                .work_fn = work_fn,
                .context = context,
                .total_items = total_items,
                .chunk_size = chunk_size,
                .next_chunk = std.atomic.Value(usize).init(0),
                .total_chunks = total_chunks,
            };
        }

        /// Start all worker threads and wait for completion.
        pub fn run(self: *Self) !void {
            // Spawn worker threads
            for (self.threads, 0..) |*thread, i| {
                thread.* = try std.Thread.spawn(.{}, workerLoop, .{ self, i });
            }

            // Wait for all threads to complete
            for (self.threads) |thread| {
                thread.join();
            }
        }

        /// Worker thread main loop - grab chunks and process them.
        fn workerLoop(self: *Self, thread_id: usize) void {
            _ = thread_id;

            while (true) {
                // Atomically grab the next chunk
                const chunk_idx = self.next_chunk.fetchAdd(1, .seq_cst);

                if (chunk_idx >= self.total_chunks) {
                    break; // No more work
                }

                // Calculate chunk bounds
                const chunk_start = chunk_idx * self.chunk_size;
                const chunk_end = @min(chunk_start + self.chunk_size, self.total_items);

                // Execute work function
                const result = self.work_fn(self.context, chunk_start, chunk_end);
                self.results[chunk_idx] = result;
            }
        }

        /// Get all results after run() completes.
        pub fn getResults(self: *const Self) []const Result {
            return self.results[0..self.total_chunks];
        }

        /// Deinitialize and free resources.
        pub fn deinit(self: *Self) void {
            self.allocator.free(self.threads);
            self.allocator.free(self.results);
        }
    };
}

/// Get the number of CPU cores available.
pub fn getCpuCount() usize {
    return std.Thread.getCpuCount() catch 1;
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

test "ThreadPool - basic parallel sum" {
    const allocator = std.testing.allocator;

    const Context = struct {
        data: []const u32,
    };

    const work_fn = struct {
        fn sum(ctx: Context, start: usize, end: usize) u64 {
            var total: u64 = 0;
            for (ctx.data[start..end]) |v| {
                total += v;
            }
            return total;
        }
    }.sum;

    var data: [100]u32 = undefined;
    for (&data, 0..) |*d, i| {
        d.* = @intCast(i + 1);
    }

    const ctx = Context{ .data = &data };

    var pool = try ThreadPool(Context, u64).init(
        allocator,
        4,
        work_fn,
        ctx,
        100,
        25,
    );
    defer pool.deinit();

    try pool.run();

    var total: u64 = 0;
    for (pool.getResults()) |r| {
        total += r;
    }

    // Sum of 1..100 = 5050
    try std.testing.expectEqual(@as(u64, 5050), total);
}

test "ThreadPool - single thread" {
    const allocator = std.testing.allocator;

    const Context = struct {
        value: u32,
    };

    const work_fn = struct {
        fn compute(ctx: Context, start: usize, end: usize) u32 {
            _ = start;
            _ = end;
            return ctx.value * 2;
        }
    }.compute;

    var pool = try ThreadPool(Context, u32).init(
        allocator,
        1,
        work_fn,
        Context{ .value = 21 },
        1,
        1,
    );
    defer pool.deinit();

    try pool.run();

    try std.testing.expectEqual(@as(u32, 42), pool.getResults()[0]);
}
