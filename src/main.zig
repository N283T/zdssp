const std = @import("std");
const zdssp = @import("zdssp");
const dssp = zdssp.dssp;
const json_writer = zdssp.json_writer;
const json_parser = zdssp.json_parser;
const mmcif_parser = zdssp.mmcif_parser;
const pdb_parser = zdssp.pdb_parser;
const batch = zdssp.batch;
const gzip = zdssp.gzip;

/// Maximum file size for reading (256 MB)
const MAX_FILE_SIZE = 256 * 1024 * 1024;

/// Output write buffer size (256 KB — reduces write syscalls vs 8 KB default)
const OUTPUT_BUF_SIZE = 256 * 1024;

/// Write timing data to JSON file for single file mode
fn writeTimingJson(
    path: []const u8,
    n_residues: usize,
    parse_time_ns: u64,
    timings: ?dssp.StepTimings,
) !void {
    const file = try std.fs.cwd().createFile(path, .{});
    defer file.close();

    var write_buf: [4096]u8 = undefined;
    var buffered = file.writer(&write_buf);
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

/// Supported input file formats
const InputFormat = enum {
    json,
    mmcif,
    pdb,
};

pub fn main() !void {
    var gpa: std.heap.GeneralPurposeAllocator(.{}) = .init;
    defer _ = gpa.deinit();
    const allocator = gpa.allocator();

    const args = try std.process.argsAlloc(allocator);
    defer std.process.argsFree(allocator, args);

    var config = CliConfig{};
    var i: usize = 1;
    while (i < args.len) : (i += 1) {
        const arg = args[i];
        if (std.mem.eql(u8, arg, "--input") or std.mem.eql(u8, arg, "-i")) {
            i += 1;
            if (i >= args.len) return fatal("--input requires a file path");
            config.input_path = args[i];
        } else if (std.mem.eql(u8, arg, "--output") or std.mem.eql(u8, arg, "-o")) {
            i += 1;
            if (i >= args.len) return fatal("--output requires a file path");
            config.output_path = args[i];
        } else if (std.mem.eql(u8, arg, "--format") or std.mem.eql(u8, arg, "-f")) {
            i += 1;
            if (i >= args.len) return fatal("--format requires json or legacy");
            if (std.mem.eql(u8, args[i], "json")) {
                config.output_format = .json;
            } else if (std.mem.eql(u8, args[i], "legacy")) {
                config.output_format = .legacy;
            } else {
                return fatal("--format must be 'json' or 'legacy'");
            }
        } else if (std.mem.eql(u8, arg, "--input-format")) {
            i += 1;
            if (i >= args.len) return fatal("--input-format requires json, cif, or pdb");
            if (std.mem.eql(u8, args[i], "json")) {
                config.input_format = .json;
            } else if (std.mem.eql(u8, args[i], "cif") or std.mem.eql(u8, args[i], "mmcif")) {
                config.input_format = .mmcif;
            } else if (std.mem.eql(u8, args[i], "pdb")) {
                config.input_format = .pdb;
            } else {
                return fatal("--input-format must be 'json', 'cif', 'mmcif', or 'pdb'");
            }
        } else if (std.mem.eql(u8, arg, "--no-accessibility")) {
            config.no_accessibility = true;
        } else if (std.mem.eql(u8, arg, "--pp-stretch")) {
            i += 1;
            if (i >= args.len) return fatal("--pp-stretch requires 2 or 3");
            config.pp_stretch = std.fmt.parseInt(u32, args[i], 10) catch return fatal("--pp-stretch must be 2 or 3");
            if (config.pp_stretch != 2 and config.pp_stretch != 3) return fatal("--pp-stretch must be 2 or 3");
        } else if (std.mem.eql(u8, arg, "--model")) {
            i += 1;
            if (i >= args.len) return fatal("--model requires a number");
            config.model_num = std.fmt.parseInt(u32, args[i], 10) catch return fatal("--model must be a positive integer");
        } else if (std.mem.eql(u8, arg, "--timing")) {
            config.show_timing = true;
        } else if (std.mem.eql(u8, arg, "--timing-json")) {
            i += 1;
            if (i >= args.len) return fatal("--timing-json requires a file path");
            config.timing_json_path = args[i];
        } else if (std.mem.startsWith(u8, arg, "--n-threads=")) {
            const value = arg["--n-threads=".len..];
            config.n_threads = std.fmt.parseInt(usize, value, 10) catch return fatal("--n-threads must be a non-negative integer");
        } else if (std.mem.eql(u8, arg, "--n-threads")) {
            i += 1;
            if (i >= args.len) return fatal("--n-threads requires a number");
            config.n_threads = std.fmt.parseInt(usize, args[i], 10) catch return fatal("--n-threads must be a non-negative integer");
        } else if (std.mem.eql(u8, arg, "--output-dir")) {
            i += 1;
            if (i >= args.len) return fatal("--output-dir requires a directory path");
            config.output_dir = args[i];
        } else if (std.mem.eql(u8, arg, "--parallelism")) {
            i += 1;
            if (i >= args.len) return fatal("--parallelism requires 'auto', 'file', or 'residue'");
            if (std.mem.eql(u8, args[i], "auto")) {
                config.parallelism = .auto;
            } else if (std.mem.eql(u8, args[i], "file")) {
                config.parallelism = .file;
            } else if (std.mem.eql(u8, args[i], "residue")) {
                config.parallelism = .residue;
            } else {
                return fatal("--parallelism must be 'auto', 'file', or 'residue'");
            }
        } else if (std.mem.eql(u8, arg, "--quiet") or std.mem.eql(u8, arg, "-q")) {
            config.quiet = true;
        } else if (std.mem.eql(u8, arg, "--recursive") or std.mem.eql(u8, arg, "-r")) {
            config.recursive = true;
        } else if (std.mem.eql(u8, arg, "--help") or std.mem.eql(u8, arg, "-h")) {
            printUsage();
            return;
        } else {
            // Treat as input file if no flag prefix
            if (arg.len > 0 and arg[0] != '-') {
                config.input_path = arg;
            } else {
                std.debug.print("Unknown option: {s}\n", .{arg});
                return fatal("Use --help for usage information");
            }
        }
    }

    if (config.input_path == null) {
        return fatal("No input file specified. Use --input FILE or --help.");
    }

    const input_path = config.input_path.?;

    // Check if input is a directory (batch mode)
    const is_directory = blk: {
        const stat = std.fs.cwd().statFile(input_path) catch break :blk false;
        break :blk stat.kind == .directory;
    };

    if (is_directory) {
        // Batch mode
        return runBatchMode(allocator, input_path, config);
    }

    // Single file mode
    // Auto-detect input format from extension if not specified
    const input_format = config.input_format orelse detectFormat(input_path);

    // Start timing for parsing
    var timer = std.time.Timer.start() catch null;
    var parse_time_ns: u64 = 0;

    // Read input file (handles gzip compression automatically)
    const input_data = gzip.readFileMaybeCompressed(allocator, input_path, MAX_FILE_SIZE) catch |err| {
        std.debug.print("Error reading input file: {}\n", .{err});
        return fatal("Could not read input file");
    };
    defer allocator.free(input_data);

    // Parse input file
    const parse_result = switch (input_format) {
        .json => blk: {
            break :blk json_parser.parseJsonInput(allocator, input_data) catch |err| {
                std.debug.print("Error parsing JSON: {}\n", .{err});
                return fatal("JSON parsing failed");
            };
        },
        .mmcif => blk: {
            var parser = mmcif_parser.MmcifParser.init(allocator);
            parser.model_num = config.model_num;
            break :blk parser.parse(input_data) catch |err| {
                std.debug.print("Error parsing mmCIF: {}\n", .{err});
                return fatal("mmCIF parsing failed");
            };
        },
        .pdb => blk: {
            var parser = pdb_parser.PdbParser.init(allocator);
            parser.model_num = config.model_num;
            break :blk parser.parse(input_data) catch |err| {
                std.debug.print("Error parsing PDB: {}\n", .{err});
                return fatal("PDB parsing failed");
            };
        },
    };

    // Record parse time
    if (timer) |*t| {
        parse_time_ns = t.read();
        t.reset();
    }

    // Run DSSP calculation
    const collect_timing = config.show_timing or config.timing_json_path != null;
    const dssp_config = dssp.DsspConfig{
        .pp_stretch = config.pp_stretch,
        .calculate_accessibility = !config.no_accessibility,
        .n_threads = config.n_threads,
        .collect_timing = collect_timing,
    };

    var result = dssp.calculateFromParseResult(allocator, parse_result, dssp_config) catch |err| {
        std.debug.print("Error in DSSP calculation: {}\n", .{err});
        return fatal("DSSP calculation failed");
    };
    defer result.deinit();

    // Print timing if requested (to stderr for easy parsing)
    if (config.show_timing) {
        const parse_ms = @as(f64, @floatFromInt(parse_time_ns)) / 1_000_000.0;
        if (result.timings) |t| {
            const toMs = struct {
                fn f(ns: u64) f64 {
                    return @as(f64, @floatFromInt(ns)) / 1_000_000.0;
                }
            }.f;
            std.debug.print(
                \\TIMING: residues={d} parse_ms={d:.3} chain_breaks_ms={d:.3} hydrogen_ms={d:.3} geometry_ms={d:.3} near_pairs_ms={d:.3} hbond_ms={d:.3} beta_sheet_ms={d:.3} helix_ms={d:.3} pp_helix_ms={d:.3} accessibility_ms={d:.3} calc_total_ms={d:.3}
                \\
            , .{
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
            });
        } else {
            std.debug.print("TIMING: residues={d} parse_ms={d:.3}\n", .{
                result.statistics.total_residues,
                parse_ms,
            });
        }
    }

    // Write timing to JSON file if requested
    if (config.timing_json_path) |timing_path| {
        writeTimingJson(
            timing_path,
            result.statistics.total_residues,
            parse_time_ns,
            result.timings,
        ) catch |err| {
            std.debug.print("Error writing timing JSON: {}\n", .{err});
            return fatal("Could not write timing JSON file");
        };
    }

    // Write output
    var write_buf: [OUTPUT_BUF_SIZE]u8 = undefined;
    if (config.output_path) |output_path| {
        const file = std.fs.cwd().createFile(output_path, .{}) catch |err| {
            std.debug.print("Error creating output file: {}\n", .{err});
            return fatal("Could not create output file");
        };
        defer file.close();

        var writer = file.writer(&write_buf);
        switch (config.output_format) {
            .json => try json_writer.writeJson(&writer.interface, &result),
            .legacy => try json_writer.writeLegacy(&writer.interface, &result),
        }
        try writer.interface.flush();
    } else {
        const stdout = std.fs.File.stdout();
        var writer = stdout.writer(&write_buf);
        switch (config.output_format) {
            .json => try json_writer.writeJson(&writer.interface, &result),
            .legacy => try json_writer.writeLegacy(&writer.interface, &result),
        }
        try writer.interface.flush();
    }
}

/// Detect input format from file extension
/// Handles .gz compressed files (e.g., file.pdb.gz is detected as PDB)
fn detectFormat(path: []const u8) InputFormat {
    // Strip .gz extension if present
    const base_path = gzip.stripGzExtension(path);

    // Find the last dot in the path
    var dot_pos: ?usize = null;
    for (base_path, 0..) |c, i| {
        if (c == '.') dot_pos = i;
    }

    if (dot_pos) |pos| {
        const ext = base_path[pos..];
        if (std.mem.eql(u8, ext, ".json")) return .json;
        if (std.mem.eql(u8, ext, ".cif") or std.mem.eql(u8, ext, ".mmcif")) return .mmcif;
        if (std.mem.eql(u8, ext, ".pdb") or std.mem.eql(u8, ext, ".ent")) return .pdb;
    }

    // Default to mmCIF (most common for modern structures)
    return .mmcif;
}

const CliConfig = struct {
    input_path: ?[]const u8 = null,
    output_path: ?[]const u8 = null,
    output_format: json_writer.OutputFormat = .json,
    input_format: ?InputFormat = null,
    no_accessibility: bool = false,
    pp_stretch: u32 = 3,
    model_num: ?u32 = 1,
    show_timing: bool = false,
    timing_json_path: ?[]const u8 = null, // Write timing data to JSON file
    n_threads: usize = 0, // 0 = auto-detect
    // Batch mode options
    output_dir: ?[]const u8 = null,
    parallelism: batch.Parallelism = .auto,
    quiet: bool = false,
    recursive: bool = false, // Recursively scan subdirectories
};

/// Run batch processing on a directory
fn runBatchMode(allocator: std.mem.Allocator, input_dir: []const u8, config: CliConfig) !void {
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

    var result = batch.runBatch(allocator, input_dir, config.output_dir, batch_config) catch |err| {
        std.debug.print("Batch processing failed: {}\n", .{err});
        return fatal("Batch processing failed");
    };
    defer result.deinit();

    // Print summary unless quiet
    if (!config.quiet) {
        result.printSummary(config.show_timing);
    }

    // Write timing to JSON file if requested
    if (config.timing_json_path) |timing_path| {
        batch.writeTimingJson(result, timing_path) catch |err| {
            std.debug.print("Error writing timing JSON: {}\n", .{err});
            return fatal("Could not write timing JSON file");
        };
    }

    // Exit with error if any files failed
    if (result.failed > 0) {
        std.process.exit(1);
    }
}

fn printUsage() void {
    const usage =
        \\zdssp: Dictionary of Secondary Structure of Proteins
        \\
        \\Usage: zdssp [OPTIONS] [INPUT_FILE_OR_DIR]
        \\
        \\Supported input formats:
        \\  - mmCIF (.cif, .mmcif)
        \\  - PDB (.pdb, .ent)
        \\  - JSON (.json) - internal format with pre-parsed atoms
        \\
        \\Options:
        \\  -i, --input FILE       Input structure file or directory
        \\  -o, --output FILE      Output file (default: stdout, single file mode only)
        \\  -f, --format FORMAT    Output format: json or legacy (default: json)
        \\      --input-format FMT Input format: json, cif, mmcif, or pdb (auto-detected)
        \\      --model N          Model number to process (default: 1)
        \\      --no-accessibility Skip surface accessibility calculation
        \\      --pp-stretch N     PP-II helix stretch length: 2 or 3 (default: 3)
        \\      --n-threads N      Number of threads (default: auto-detect, 1 = single-threaded)
        \\      --timing           Show timing breakdown to stderr (human-readable)
        \\      --timing-json FILE Write timing data to JSON file (machine-readable)
        \\  -h, --help             Show this help
        \\
        \\Batch mode options (when input is a directory):
        \\      --output-dir DIR   Output directory for batch results
        \\      --parallelism MODE Parallelism: auto (default), file, or residue
        \\  -r, --recursive        Recursively scan subdirectories
        \\  -q, --quiet            Suppress progress output
        \\
        \\Examples:
        \\  zdssp 1CRN.cif                      # Process mmCIF, output JSON
        \\  zdssp 1CRN.pdb -f legacy            # Process PDB, output legacy format
        \\  zdssp 1CRN.cif -o result.dssp -f legacy
        \\  zdssp ./structures/ --output-dir ./results/  # Batch process directory
        \\  zdssp ./structures/ --parallelism file -q    # Parallel batch, quiet mode
        \\  zdssp ./structures/ -r --output-dir ./results/  # Recursive batch
        \\
    ;
    std.debug.print("{s}", .{usage});
}

fn fatal(msg: []const u8) noreturn {
    std.debug.print("Error: {s}\n", .{msg});
    std.process.exit(1);
}

test "CLI config defaults" {
    const config = CliConfig{};
    try std.testing.expectEqual(@as(?[]const u8, null), config.input_path);
    try std.testing.expectEqual(json_writer.OutputFormat.json, config.output_format);
    try std.testing.expectEqual(@as(u32, 3), config.pp_stretch);
}

test "detectFormat" {
    try std.testing.expectEqual(InputFormat.json, detectFormat("test.json"));
    try std.testing.expectEqual(InputFormat.mmcif, detectFormat("test.cif"));
    try std.testing.expectEqual(InputFormat.mmcif, detectFormat("test.mmcif"));
    try std.testing.expectEqual(InputFormat.pdb, detectFormat("test.pdb"));
    try std.testing.expectEqual(InputFormat.pdb, detectFormat("test.ent"));
    try std.testing.expectEqual(InputFormat.mmcif, detectFormat("test")); // default
}
