const std = @import("std");
const zdssp = @import("zdssp");
const dssp = zdssp.dssp;
const json_writer = zdssp.json_writer;
const json_parser = zdssp.json_parser;
const mmcif_parser = zdssp.mmcif_parser;
const pdb_parser = zdssp.pdb_parser;
const batch = zdssp.batch;
const gzip = zdssp.gzip;
const cli = zdssp.cli;
const log = zdssp.log;
const mmcif_writer = zdssp.mmcif_writer;

/// Output write buffer size (256 KB — reduces write syscalls vs 8 KB default)
const OUTPUT_BUF_SIZE = 256 * 1024;

/// Write timing data to JSON file for single file mode
fn writeTimingJson(
    io: std.Io,
    path: []const u8,
    n_residues: usize,
    parse_time_ns: u64,
    timings: ?dssp.StepTimings,
) !void {
    const file = try std.Io.Dir.cwd().createFile(io, path, .{});
    defer file.close(io);

    var buf: [4096]u8 = undefined;
    var buffered = std.Io.File.Writer.initStreaming(file, io, &buf);
    const writer = &buffered.interface;

    const toMs = struct {
        fn f(ns: u64) f64 {
            return @as(f64, @floatFromInt(ns)) / 1_000_000.0;
        }
    }.f;

    try writer.writeAll("{");
    try writer.print("\"residues\":{d}", .{n_residues});
    try writer.print(",\"parse_ms\":{d:.3}", .{toMs(parse_time_ns)});

    if (timings) |t| {
        try writer.writeAll(",\"dssp\":{");
        try writer.print("\"chain_breaks_ms\":{d:.3}", .{toMs(t.chain_breaks_ns)});
        try writer.print(",\"hydrogen_ms\":{d:.3}", .{toMs(t.hydrogen_ns)});
        try writer.print(",\"geometry_ms\":{d:.3}", .{toMs(t.geometry_ns)});
        try writer.print(",\"near_pairs_ms\":{d:.3}", .{toMs(t.near_pairs_ns)});
        try writer.print(",\"hbond_ms\":{d:.3}", .{toMs(t.hbond_ns)});
        try writer.print(",\"beta_sheet_ms\":{d:.3}", .{toMs(t.beta_sheet_ns)});
        try writer.print(",\"helix_ms\":{d:.3}", .{toMs(t.helix_ns)});
        try writer.print(",\"pp_helix_ms\":{d:.3}", .{toMs(t.pp_helix_ns)});
        try writer.print(",\"accessibility_ms\":{d:.3}", .{toMs(t.accessibility_ns)});
        try writer.print(",\"total_ms\":{d:.3}", .{toMs(t.total_ns)});
        try writer.writeAll("}");
        try writer.print(",\"total_ms\":{d:.3}", .{toMs(parse_time_ns + t.total_ns)});
    } else {
        try writer.print(",\"total_ms\":{d:.3}", .{toMs(parse_time_ns)});
    }

    try writer.writeAll("}\n");
    try buffered.interface.flush();
}

pub fn main(init: std.process.Init) !void {
    const allocator = init.gpa;
    const io = init.io;

    const args_z = try init.minimal.args.toSlice(init.arena.allocator());
    const args: []const []const u8 = @ptrCast(args_z);

    const config = cli.parseArgs(args) orelse return;

    if (config.input_path == null) {
        cli.fatal("No input file specified. Use --input FILE or --help.");
    }

    const input_path = config.input_path.?;

    // Check if input is a directory (batch mode)
    const is_directory = blk: {
        const stat = std.Io.Dir.cwd().statFile(io, input_path, .{}) catch break :blk false;
        break :blk stat.kind == .directory;
    };

    if (is_directory) {
        return runBatchMode(allocator, io, input_path, config);
    }

    // Single file mode
    const input_format = config.input_format orelse cli.detectFormat(input_path);

    // Start timing for parsing
    const parse_start = std.Io.Timestamp.now(io, .awake);
    var parse_time_ns: u64 = 0;

    // Read input file (handles gzip compression automatically)
    const input_data = gzip.readFileMaybeCompressed(allocator, io, input_path) catch |err| {
        log.err("Error reading input file: {}\n", .{err});
        cli.fatal("Could not read input file");
    };
    defer allocator.free(input_data);

    // Parse input file
    const parse_result = switch (input_format) {
        .json => blk: {
            break :blk json_parser.parseJsonInput(allocator, input_data) catch |err| {
                log.err("Error parsing JSON: {}\n", .{err});
                cli.fatal("JSON parsing failed");
            };
        },
        .mmcif => blk: {
            var parser = mmcif_parser.MmcifParser.init(allocator);
            parser.model_num = config.model_num;
            break :blk parser.parse(input_data) catch |err| {
                log.err("Error parsing mmCIF: {}\n", .{err});
                cli.fatal("mmCIF parsing failed");
            };
        },
        .pdb => blk: {
            var parser = pdb_parser.PdbParser.init(allocator);
            parser.model_num = config.model_num;
            break :blk parser.parse(input_data) catch |err| {
                log.err("Error parsing PDB: {}\n", .{err});
                cli.fatal("PDB parsing failed");
            };
        },
    };

    // Record parse time
    parse_time_ns = @intCast(parse_start.untilNow(io, .awake).nanoseconds);
    const dssp_start = std.Io.Timestamp.now(io, .awake);
    _ = dssp_start;

    // Run DSSP calculation
    const collect_timing = config.show_timing or config.timing_json_path != null;
    const dssp_config = dssp.DsspConfig{
        .pp_stretch = config.pp_stretch,
        .calculate_accessibility = !config.no_accessibility,
        .n_threads = config.n_threads,
        .collect_timing = collect_timing,
    };

    var result = dssp.calculateFromParseResult(allocator, io, parse_result, dssp_config) catch |err| {
        log.err("Error in DSSP calculation: {}\n", .{err});
        cli.fatal("DSSP calculation failed");
    };
    defer result.deinit();

    // Print timing if requested
    if (config.show_timing) {
        const parse_ms = @as(f64, @floatFromInt(parse_time_ns)) / 1_000_000.0;
        if (result.timings) |t| {
            const toMs = struct {
                fn f(ns: u64) f64 {
                    return @as(f64, @floatFromInt(ns)) / 1_000_000.0;
                }
            }.f;
            log.err(
                "TIMING: residues={d} parse_ms={d:.3} chain_breaks_ms={d:.3} hydrogen_ms={d:.3} geometry_ms={d:.3} near_pairs_ms={d:.3} hbond_ms={d:.3} beta_sheet_ms={d:.3} helix_ms={d:.3} pp_helix_ms={d:.3} accessibility_ms={d:.3} calc_total_ms={d:.3}\n",
                .{
                    result.statistics.total_residues,
                    parse_ms,
                    toMs(t.chain_breaks_ns),
                    toMs(t.hydrogen_ns),
                    toMs(t.geometry_ns),
                    toMs(t.near_pairs_ns),
                    toMs(t.hbond_ns),
                    toMs(t.beta_sheet_ns),
                    toMs(t.helix_ns),
                    toMs(t.pp_helix_ns),
                    toMs(t.accessibility_ns),
                    toMs(t.total_ns),
                },
            );
        } else {
            log.err("TIMING: residues={d} parse_ms={d:.3}\n", .{
                result.statistics.total_residues,
                parse_ms,
            });
        }
    }

    // Write timing to JSON file if requested
    if (config.timing_json_path) |timing_path| {
        writeTimingJson(
            io,
            timing_path,
            result.statistics.total_residues,
            parse_time_ns,
            result.timings,
        ) catch |err| {
            log.err("Error writing timing JSON: {}\n", .{err});
            cli.fatal("Could not write timing JSON file");
        };
    }

    // Write output
    var write_buf: [OUTPUT_BUF_SIZE]u8 = undefined;
    if (config.output_path) |output_path| {
        const file = std.Io.Dir.cwd().createFile(io, output_path, .{}) catch |err| {
            log.err("Error creating output file: {}\n", .{err});
            cli.fatal("Could not create output file");
        };
        defer file.close(io);

        var writer = std.Io.File.Writer.initStreaming(file, io, &write_buf);
        switch (config.output_format) {
            .json => try json_writer.writeJson(&writer.interface, &result),
            .json_flat => try json_writer.writeJsonFlat(&writer.interface, &result),
            .legacy => try json_writer.writeLegacy(&writer.interface, &result),
            .csv => try json_writer.writeCsv(&writer.interface, &result, ','),
            .tsv => try json_writer.writeCsv(&writer.interface, &result, '\t'),
            .mmcif => try mmcif_writer.writeMmcifAnnotation(&writer.interface, input_data, &result),
        }
        try writer.interface.flush();
    } else {
        const stdout = std.Io.File.stdout();
        var writer = std.Io.File.Writer.initStreaming(stdout, io, &write_buf);
        switch (config.output_format) {
            .json => try json_writer.writeJson(&writer.interface, &result),
            .json_flat => try json_writer.writeJsonFlat(&writer.interface, &result),
            .legacy => try json_writer.writeLegacy(&writer.interface, &result),
            .csv => try json_writer.writeCsv(&writer.interface, &result, ','),
            .tsv => try json_writer.writeCsv(&writer.interface, &result, '\t'),
            .mmcif => try mmcif_writer.writeMmcifAnnotation(&writer.interface, input_data, &result),
        }
        try writer.interface.flush();
    }
}

/// Run batch processing on a directory
fn runBatchMode(allocator: std.mem.Allocator, io: std.Io, input_dir: []const u8, config: cli.Config) !void {
    const batch_config = batch.BatchConfig{
        .n_threads = config.n_threads,
        .parallelism = config.parallelism,
        .input_format = if (config.input_format) |fmt| switch (fmt) {
            .json => batch.InputFormat.json,
            .mmcif => batch.InputFormat.mmcif,
            .pdb => batch.InputFormat.pdb,
        } else batch.InputFormat.auto,
        .output_format = config.output_format,
        .pp_stretch = config.pp_stretch,
        .model_num = config.model_num,
        .calculate_accessibility = !config.no_accessibility,
        .show_timing = config.show_timing,
        .timing_json_path = config.timing_json_path,
        .quiet = config.quiet,
        .recursive = config.recursive,
    };

    var result = batch.runBatch(allocator, io, input_dir, config.output_dir, batch_config) catch |err| {
        log.err("Batch processing failed: {}\n", .{err});
        cli.fatal("Batch processing failed");
    };
    defer result.deinit();

    // Print summary unless quiet
    if (!config.quiet) {
        result.printSummary(config.show_timing);
    }

    // Write timing to JSON file if requested
    if (config.timing_json_path) |timing_path| {
        batch.writeTimingJson(io, result, timing_path) catch |err| {
            log.err("Error writing timing JSON: {}\n", .{err});
            cli.fatal("Could not write timing JSON file");
        };
    }

    // Exit with error if any files failed
    if (result.failed > 0) {
        std.process.exit(1);
    }
}
