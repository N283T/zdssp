const std = @import("std");
const Allocator = std.mem.Allocator;

// ---------------------------------------------------------------------------
// Thread pool for parallel batch processing
// ---------------------------------------------------------------------------

/// A simple thread pool for embarrassingly parallel workloads.
///
/// Work is divided into fixed-size chunks. Worker threads atomically grab
/// the next available chunk until all chunks are processed.
pub fn ThreadPool(comptime Context: type, comptime Result: type) type {
    return struct {
        const Self = @This();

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

        pub fn run(self: *Self) !void {
            for (self.threads) |*thread| {
                thread.* = try std.Thread.spawn(.{}, workerLoop, .{self});
            }

            for (self.threads) |thread| {
                thread.join();
            }
        }

        fn workerLoop(self: *Self) void {
            while (true) {
                const chunk_idx = self.next_chunk.fetchAdd(1, .seq_cst);
                if (chunk_idx >= self.total_chunks) break;

                const chunk_start = chunk_idx * self.chunk_size;
                const chunk_end = @min(chunk_start + self.chunk_size, self.total_items);

                self.results[chunk_idx] = self.work_fn(self.context, chunk_start, chunk_end);
            }
        }

        pub fn getResults(self: *const Self) []const Result {
            return self.results[0..self.total_chunks];
        }

        pub fn deinit(self: *Self) void {
            self.allocator.free(self.threads);
            self.allocator.free(self.results);
        }
    };
}

/// Run a parallel for loop with reduction.
///
/// Falls back to single-threaded execution for small workloads or when
/// n_threads <= 1.
pub fn parallelFor(
    comptime Context: type,
    comptime Result: type,
    allocator: Allocator,
    n_threads: usize,
    work_fn: *const fn (Context, usize, usize) Result,
    context: Context,
    total_items: usize,
    chunk_size: usize,
    reduce_fn: *const fn ([]const Result) Result,
) !Result {
    if (total_items == 0) {
        const empty: []const Result = &.{};
        return reduce_fn(empty);
    }

    if (n_threads <= 1 or total_items <= chunk_size) {
        const result = work_fn(context, 0, total_items);
        const single: []const Result = &.{result};
        return reduce_fn(single);
    }

    var pool = try ThreadPool(Context, Result).init(
        allocator,
        n_threads,
        work_fn,
        context,
        total_items,
        chunk_size,
    );
    defer pool.deinit();

    try pool.run();

    return reduce_fn(pool.getResults());
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

test "ThreadPool - basic sum" {
    const allocator = std.testing.allocator;

    const Context = struct {
        data: []const i32,
    };

    const work_fn = struct {
        fn call(ctx: Context, start: usize, end: usize) i64 {
            var sum: i64 = 0;
            for (ctx.data[start..end]) |val| {
                sum += val;
            }
            return sum;
        }
    }.call;

    const data = [_]i32{ 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 };
    const context = Context{ .data = &data };

    var pool = try ThreadPool(Context, i64).init(
        allocator,
        4,
        work_fn,
        context,
        data.len,
        3,
    );
    defer pool.deinit();

    try pool.run();

    var total: i64 = 0;
    for (pool.getResults()) |r| {
        total += r;
    }
    try std.testing.expectEqual(@as(i64, 55), total);
}

test "parallelFor - sum reduction" {
    const allocator = std.testing.allocator;

    const Context = struct { data: []const i32 };

    const work_fn = struct {
        fn call(ctx: Context, start: usize, end: usize) i64 {
            var sum: i64 = 0;
            for (ctx.data[start..end]) |val| {
                sum += val;
            }
            return sum;
        }
    }.call;

    const reduce_fn = struct {
        fn call(results: []const i64) i64 {
            var total: i64 = 0;
            for (results) |r| {
                total += r;
            }
            return total;
        }
    }.call;

    const data = [_]i32{ 1, 2, 3, 4, 5, 6, 7, 8, 9, 10 };
    const context = Context{ .data = &data };

    const result = try parallelFor(
        Context,
        i64,
        allocator,
        4,
        work_fn,
        context,
        data.len,
        3,
        reduce_fn,
    );

    try std.testing.expectEqual(@as(i64, 55), result);
}

test "parallelFor - empty input" {
    const allocator = std.testing.allocator;
    const Context = struct {};

    const work_fn = struct {
        fn call(_: Context, _: usize, _: usize) i64 {
            return 0;
        }
    }.call;

    const reduce_fn = struct {
        fn call(results: []const i64) i64 {
            var total: i64 = 0;
            for (results) |r| total += r;
            return total;
        }
    }.call;

    const result = try parallelFor(
        Context, i64, allocator, 4, work_fn, Context{}, 0, 10, reduce_fn,
    );
    try std.testing.expectEqual(@as(i64, 0), result);
}

test "ThreadPool - invalid chunk size" {
    const allocator = std.testing.allocator;
    const Context = struct {};
    const work_fn = struct {
        fn call(_: Context, _: usize, _: usize) i64 { return 0; }
    }.call;

    const result = ThreadPool(Context, i64).init(allocator, 4, work_fn, Context{}, 10, 0);
    try std.testing.expectError(error.InvalidChunkSize, result);
}

test "ThreadPool - invalid thread count" {
    const allocator = std.testing.allocator;
    const Context = struct {};
    const work_fn = struct {
        fn call(_: Context, _: usize, _: usize) i64 { return 0; }
    }.call;

    const result = ThreadPool(Context, i64).init(allocator, 0, work_fn, Context{}, 10, 5);
    try std.testing.expectError(error.InvalidThreadCount, result);
}
