//! CLI argument parsing and configuration for zdssp.

const std = @import("std");
const batch = @import("batch.zig");
const json_writer = @import("json_writer.zig");
const gzip = @import("gzip.zig");
const log = @import("log.zig");

/// Supported input file formats
pub const InputFormat = enum {
    json,
    mmcif,
    pdb,
};

/// CLI configuration
pub const Config = struct {
    input_path: ?[]const u8 = null,
    output_path: ?[]const u8 = null,
    output_format: json_writer.OutputFormat = .json,
    input_format: ?InputFormat = null,
    no_accessibility: bool = false,
    pp_stretch: u32 = 3,
    model_num: ?u32 = 1,
    show_timing: bool = false,
    timing_json_path: ?[]const u8 = null,
    n_threads: usize = 0, // 0 = auto-detect
    // Batch mode options
    output_dir: ?[]const u8 = null,
    parallelism: batch.Parallelism = .file,
    quiet: bool = false,
    recursive: bool = false,
};

/// Parse command-line arguments into Config.
/// Returns null if --help was requested (usage already printed).
pub fn parseArgs(args: []const []const u8) ?Config {
    var config = Config{};
    var i: usize = 1;
    while (i < args.len) : (i += 1) {
        const arg = args[i];
        if (std.mem.eql(u8, arg, "--input") or std.mem.eql(u8, arg, "-i")) {
            i += 1;
            if (i >= args.len) fatal("--input requires a file path");
            config.input_path = args[i];
        } else if (std.mem.eql(u8, arg, "--output") or std.mem.eql(u8, arg, "-o")) {
            i += 1;
            if (i >= args.len) fatal("--output requires a file path");
            config.output_path = args[i];
        } else if (std.mem.eql(u8, arg, "--format") or std.mem.eql(u8, arg, "-f")) {
            i += 1;
            if (i >= args.len) fatal("--format requires json or legacy");
            if (std.mem.eql(u8, args[i], "json")) {
                config.output_format = .json;
            } else if (std.mem.eql(u8, args[i], "json-flat")) {
                config.output_format = .json_flat;
            } else if (std.mem.eql(u8, args[i], "legacy")) {
                config.output_format = .legacy;
            } else if (std.mem.eql(u8, args[i], "csv")) {
                config.output_format = .csv;
            } else if (std.mem.eql(u8, args[i], "tsv")) {
                config.output_format = .tsv;
            } else if (std.mem.eql(u8, args[i], "mmcif")) {
                config.output_format = .mmcif;
            } else {
                fatal("--format must be 'json', 'json-flat', 'legacy', 'csv', 'tsv', or 'mmcif'");
            }
        } else if (std.mem.eql(u8, arg, "--input-format")) {
            i += 1;
            if (i >= args.len) fatal("--input-format requires json, cif, or pdb");
            if (std.mem.eql(u8, args[i], "json")) {
                config.input_format = .json;
            } else if (std.mem.eql(u8, args[i], "cif") or std.mem.eql(u8, args[i], "mmcif")) {
                config.input_format = .mmcif;
            } else if (std.mem.eql(u8, args[i], "pdb")) {
                config.input_format = .pdb;
            } else {
                fatal("--input-format must be 'json', 'cif', 'mmcif', or 'pdb'");
            }
        } else if (std.mem.eql(u8, arg, "--no-accessibility")) {
            config.no_accessibility = true;
        } else if (std.mem.eql(u8, arg, "--pp-stretch")) {
            i += 1;
            if (i >= args.len) fatal("--pp-stretch requires 2 or 3");
            config.pp_stretch = std.fmt.parseInt(u32, args[i], 10) catch fatal("--pp-stretch must be 2 or 3");
            if (config.pp_stretch != 2 and config.pp_stretch != 3) fatal("--pp-stretch must be 2 or 3");
        } else if (std.mem.eql(u8, arg, "--model")) {
            i += 1;
            if (i >= args.len) fatal("--model requires a number");
            config.model_num = std.fmt.parseInt(u32, args[i], 10) catch fatal("--model must be a positive integer");
        } else if (std.mem.eql(u8, arg, "--timing")) {
            config.show_timing = true;
        } else if (std.mem.eql(u8, arg, "--timing-json")) {
            i += 1;
            if (i >= args.len) fatal("--timing-json requires a file path");
            config.timing_json_path = args[i];
        } else if (std.mem.startsWith(u8, arg, "--n-threads=")) {
            const value = arg["--n-threads=".len..];
            config.n_threads = std.fmt.parseInt(usize, value, 10) catch fatal("--n-threads must be a non-negative integer");
        } else if (std.mem.eql(u8, arg, "--n-threads")) {
            i += 1;
            if (i >= args.len) fatal("--n-threads requires a number");
            config.n_threads = std.fmt.parseInt(usize, args[i], 10) catch fatal("--n-threads must be a non-negative integer");
        } else if (std.mem.eql(u8, arg, "--output-dir")) {
            i += 1;
            if (i >= args.len) fatal("--output-dir requires a directory path");
            config.output_dir = args[i];
        } else if (std.mem.eql(u8, arg, "--parallelism")) {
            i += 1;
            if (i >= args.len) fatal("--parallelism requires 'file' or 'residue'");
            if (std.mem.eql(u8, args[i], "file")) {
                config.parallelism = .file;
            } else if (std.mem.eql(u8, args[i], "residue")) {
                config.parallelism = .residue;
            } else {
                fatal("--parallelism must be 'file' or 'residue'");
            }
        } else if (std.mem.eql(u8, arg, "--quiet") or std.mem.eql(u8, arg, "-q")) {
            config.quiet = true;
            log.setQuiet(true);
        } else if (std.mem.eql(u8, arg, "--recursive") or std.mem.eql(u8, arg, "-r")) {
            config.recursive = true;
        } else if (std.mem.eql(u8, arg, "--help") or std.mem.eql(u8, arg, "-h")) {
            printUsage();
            return null;
        } else {
            // Treat as input file if no flag prefix
            if (arg.len > 0 and arg[0] != '-') {
                config.input_path = arg;
            } else {
                log.err("Unknown option: {s}\n", .{arg});
                fatal("Use --help for usage information");
            }
        }
    }
    return config;
}

/// Detect input format from file extension.
/// Handles .gz compressed files (e.g., file.pdb.gz is detected as PDB).
pub fn detectFormat(path: []const u8) InputFormat {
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

/// Print usage information to stderr.
pub fn printUsage() void {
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
        \\  -f, --format FORMAT    Output format: json, json-flat, legacy, csv, tsv, or mmcif (default: json)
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
        \\      --parallelism MODE Parallelism: file (default) or residue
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
    log.err("{s}", .{usage});
}

/// Print error message and exit with code 1.
pub fn fatal(msg: []const u8) noreturn {
    log.err("Error: {s}\n", .{msg});
    std.process.exit(1);
}

// ============================================================================
// Tests
// ============================================================================

test "Config defaults" {
    const config = Config{};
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

test "parseArgs with --help returns null" {
    const args = [_][]const u8{ "zdssp", "--help" };
    const result = parseArgs(&args);
    try std.testing.expect(result == null);
}

test "parseArgs with valid args" {
    const args = [_][]const u8{ "zdssp", "-i", "test.cif", "-f", "legacy", "--no-accessibility" };
    const config = parseArgs(&args) orelse unreachable;
    try std.testing.expectEqualStrings("test.cif", config.input_path.?);
    try std.testing.expectEqual(json_writer.OutputFormat.legacy, config.output_format);
    try std.testing.expect(config.no_accessibility);
}

test "parseArgs positional argument" {
    const args = [_][]const u8{ "zdssp", "input.cif" };
    const config = parseArgs(&args) orelse unreachable;
    try std.testing.expectEqualStrings("input.cif", config.input_path.?);
}
