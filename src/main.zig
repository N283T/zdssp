const std = @import("std");
const dssp_zig = @import("dssp_zig");
const dssp = dssp_zig.dssp;
const json_writer = dssp_zig.json_writer;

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
                config.format = .json;
            } else if (std.mem.eql(u8, args[i], "legacy")) {
                config.format = .legacy;
            } else {
                return fatal("--format must be 'json' or 'legacy'");
            }
        } else if (std.mem.eql(u8, arg, "--no-accessibility")) {
            config.no_accessibility = true;
        } else if (std.mem.eql(u8, arg, "--pp-stretch")) {
            i += 1;
            if (i >= args.len) return fatal("--pp-stretch requires 2 or 3");
            config.pp_stretch = std.fmt.parseInt(u32, args[i], 10) catch return fatal("--pp-stretch must be 2 or 3");
            if (config.pp_stretch != 2 and config.pp_stretch != 3) return fatal("--pp-stretch must be 2 or 3");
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

    // Read input file
    const input_data = std.fs.cwd().readFileAlloc(allocator, config.input_path.?, 100 * 1024 * 1024) catch |err| {
        std.debug.print("Error reading input file: {}\n", .{err});
        return fatal("Could not read input file");
    };
    defer allocator.free(input_data);

    // Run DSSP calculation
    const dssp_config = dssp.DsspConfig{
        .pp_stretch = config.pp_stretch,
        .calculate_accessibility = !config.no_accessibility,
    };

    var result = dssp.calculate(allocator, input_data, dssp_config) catch |err| {
        std.debug.print("Error in DSSP calculation: {}\n", .{err});
        return fatal("DSSP calculation failed");
    };
    defer result.deinit();

    // Write output
    var write_buf: [8192]u8 = undefined;
    if (config.output_path) |output_path| {
        const file = std.fs.cwd().createFile(output_path, .{}) catch |err| {
            std.debug.print("Error creating output file: {}\n", .{err});
            return fatal("Could not create output file");
        };
        defer file.close();

        var writer = file.writer(&write_buf);
        switch (config.format) {
            .json => try json_writer.writeJson(&writer.interface, &result),
            .legacy => try json_writer.writeLegacy(&writer.interface, &result),
        }
        try writer.interface.flush();
    } else {
        const stdout = std.fs.File.stdout();
        var writer = stdout.writer(&write_buf);
        switch (config.format) {
            .json => try json_writer.writeJson(&writer.interface, &result),
            .legacy => try json_writer.writeLegacy(&writer.interface, &result),
        }
        try writer.interface.flush();
    }
}


const CliConfig = struct {
    input_path: ?[]const u8 = null,
    output_path: ?[]const u8 = null,
    format: json_writer.OutputFormat = .json,
    no_accessibility: bool = false,
    pp_stretch: u32 = 2,
};

fn printUsage() void {
    const usage =
        \\dssp-zig: Dictionary of Secondary Structure of Proteins
        \\
        \\Usage: dssp_zig [OPTIONS] [INPUT_FILE]
        \\
        \\Options:
        \\  -i, --input FILE       Input JSON file
        \\  -o, --output FILE      Output file (default: stdout)
        \\  -f, --format FORMAT    Output format: json or legacy (default: json)
        \\      --no-accessibility  Skip surface accessibility calculation
        \\      --pp-stretch N      PP-II helix stretch length: 2 or 3 (default: 2)
        \\  -h, --help             Show this help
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
    try std.testing.expectEqual(json_writer.OutputFormat.json, config.format);
    try std.testing.expectEqual(@as(u32, 2), config.pp_stretch);
}
