const std = @import("std");
const Allocator = std.mem.Allocator;
const types = @import("types.zig");
const residue_mod = @import("residue.zig");
const dssp_mod = @import("dssp.zig");

const Residue = residue_mod.Residue;
const StructureType = types.StructureType;
const DsspResult = dssp_mod.DsspResult;
const Statistics = dssp_mod.Statistics;

// ---------------------------------------------------------------------------
// Output format
// ---------------------------------------------------------------------------

pub const OutputFormat = enum {
    json,
    legacy,
};

// ---------------------------------------------------------------------------
// JSON output
// ---------------------------------------------------------------------------

/// Write DSSP result as JSON.
pub fn writeJson(writer: anytype, result: *const DsspResult) !void {
    try writer.writeAll("{\n");

    // Statistics
    try writer.writeAll("  \"statistics\": {\n");
    try writer.print("    \"total_residues\": {d},\n", .{result.statistics.total_residues});
    try writer.print("    \"complete_residues\": {d},\n", .{result.statistics.complete_residues});
    try writer.print("    \"chain_breaks\": {d},\n", .{result.statistics.chain_breaks});
    try writer.print("    \"hbond_count\": {d},\n", .{result.statistics.hbond_count});
    try writer.print("    \"ss_bond_count\": {d}\n", .{result.statistics.ss_bond_count});
    try writer.writeAll("  },\n");

    // Residues
    try writer.writeAll("  \"residues\": [\n");
    for (result.residues, 0..) |res, i| {
        if (i > 0) try writer.writeAll(",\n");
        try writeResidueJson(writer, &res);
    }
    try writer.writeAll("\n  ]\n");
    try writer.writeAll("}\n");
}

fn writeResidueJson(writer: anytype, res: *const Residue) !void {
    try writer.writeAll("    {\n");
    try writer.print("      \"chain_id\": \"{s}\",\n", .{res.getChainId()});
    try writer.print("      \"seq_id\": {d},\n", .{res.seq_id});
    try writer.print("      \"compound_id\": \"{s}\",\n", .{res.getCompoundId()});
    try writer.print("      \"residue_type\": \"{c}\",\n", .{res.residue_type.toChar()});
    try writer.print("      \"secondary_structure\": \"{c}\",\n", .{res.secondary_structure.toChar()});
    try writer.print("      \"accessibility\": {d:.1},\n", .{res.accessibility});

    // Angles
    try writer.writeAll("      \"angles\": {\n");
    try writeOptionalAngle(writer, "phi", res.phi, true);
    try writeOptionalAngle(writer, "psi", res.psi, true);
    try writeOptionalAngle(writer, "omega", res.omega, true);
    try writeOptionalAngle(writer, "kappa", res.kappa, true);
    try writeOptionalAngle(writer, "alpha", res.alpha, true);
    try writeOptionalAngle(writer, "tco", res.tco, false);
    try writer.writeAll("\n      },\n");

    // H-bonds
    try writer.writeAll("      \"hbonds\": {\n");
    try writeHBond(writer, "donor_0", res.hbond_donor[0], true);
    try writeHBond(writer, "donor_1", res.hbond_donor[1], true);
    try writeHBond(writer, "acceptor_0", res.hbond_acceptor[0], true);
    try writeHBond(writer, "acceptor_1", res.hbond_acceptor[1], false);
    try writer.writeAll("\n      },\n");

    // Beta sheet info
    try writer.print("      \"sheet\": {d},\n", .{res.sheet});
    try writer.print("      \"strand\": {d},\n", .{res.strand});

    // Complete flag
    const complete_str: []const u8 = if (res.complete) "true" else "false";
    try writer.print("      \"complete\": {s}\n", .{complete_str});

    try writer.writeAll("    }");
}

fn writeOptionalAngle(writer: anytype, name: []const u8, value: ?f32, trailing_comma: bool) !void {
    try writer.print("        \"{s}\": ", .{name});
    if (value) |v| {
        try writer.print("{d:.1}", .{v});
    } else {
        try writer.writeAll("null");
    }
    if (trailing_comma) try writer.writeAll(",");
}

fn writeHBond(writer: anytype, name: []const u8, hb: types.HBond, trailing_comma: bool) !void {
    try writer.print("        \"{s}\": {{\"residue\": ", .{name});
    if (hb.residue_index) |idx| {
        try writer.print("{d}", .{idx});
    } else {
        try writer.writeAll("null");
    }
    try writer.print(", \"energy\": {d:.3}}}", .{hb.energy});
    if (trailing_comma) try writer.writeAll(",");
}

// ---------------------------------------------------------------------------
// Legacy DSSP text output
// ---------------------------------------------------------------------------

/// Write DSSP result in legacy text format (fixed-width columns).
pub fn writeLegacy(writer: anytype, result: *const DsspResult) !void {
    // Header
    try writer.writeAll("  #  RESIDUE AA STRUCTURE BP1 BP2  ACC     N-H-->O    O-->H-N    N-H-->O    O-->H-N    TCO  KAPPA ALPHA  PHI   PSI    X-CA   Y-CA   Z-CA\n");

    for (result.residues, 0..) |res, i| {
        try writer.print("{d:>5} ", .{i + 1});
        try writer.print("{d:>4} ", .{res.seq_id});
        try writer.print("{s} ", .{res.getChainId()});
        try writer.print("{c}  ", .{res.residue_type.toChar()});
        try writer.print("{c}", .{res.secondary_structure.toChar()});

        for (res.helix_flags) |flag| {
            const c: u8 = switch (flag) {
                .none => ' ',
                .start => '>',
                .end => '<',
                .start_and_end => 'X',
                .middle => '3',
            };
            try writer.print("{c}", .{c});
        }

        const bend_c: u8 = if (res.bend) 'S' else ' ';
        try writer.print("{c}", .{bend_c});

        for (res.beta_partner) |bp| {
            if (bp.residue_index) |idx| {
                try writer.print("{d:>4}", .{idx + 1});
            } else {
                try writer.writeAll("   0");
            }
        }

        const sheet_c: u8 = if (res.sheet > 0 and res.sheet <= 26) @as(u8, 'A') + @as(u8, @intCast(res.sheet - 1)) else ' ';
        try writer.print("{c}", .{sheet_c});
        try writer.print("{d:>4}", .{@as(i32, @intFromFloat(@round(res.accessibility)))});

        try writeHBondLegacy(writer, res, 0, i);
        try writeHBondLegacy(writer, res, 1, i);
        try writeAcceptorLegacy(writer, res, 0, i);
        try writeAcceptorLegacy(writer, res, 1, i);

        try writeAngleLegacy(writer, res.tco, 3);
        try writeAngleLegacy(writer, res.kappa, 1);
        try writeAngleLegacy(writer, res.alpha, 1);
        try writeAngleLegacy(writer, res.phi, 1);
        try writeAngleLegacy(writer, res.psi, 1);

        try writer.print(" {d:>7.1} {d:>7.1} {d:>7.1}", .{ res.ca.x, res.ca.y, res.ca.z });
        try writer.writeAll("\n");
    }
}

fn writeHBondLegacy(writer: anytype, res: Residue, slot: usize, self_idx: usize) !void {
    const hb = res.hbond_donor[slot];
    if (hb.residue_index) |idx| {
        const offset: i32 = @as(i32, @intCast(idx)) - @as(i32, @intCast(self_idx));
        try writer.print("{d:>6},{d:>5.1}", .{ offset, hb.energy });
    } else {
        try writer.writeAll("     0,  0.0");
    }
}

fn writeAcceptorLegacy(writer: anytype, res: Residue, slot: usize, self_idx: usize) !void {
    const hb = res.hbond_acceptor[slot];
    if (hb.residue_index) |idx| {
        const offset: i32 = @as(i32, @intCast(idx)) - @as(i32, @intCast(self_idx));
        try writer.print("{d:>6},{d:>5.1}", .{ offset, hb.energy });
    } else {
        try writer.writeAll("     0,  0.0");
    }
}

fn writeAngleLegacy(writer: anytype, value: ?f32, precision: usize) !void {
    if (value) |v| {
        switch (precision) {
            3 => try writer.print(" {d:>7.3}", .{v}),
            else => try writer.print(" {d:>7.1}", .{v}),
        }
    } else {
        try writer.writeAll("  360.0");
    }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

test "writeJson - basic output" {
    const allocator = std.testing.allocator;

    var residues = [_]Residue{
        .{
            .chain_id = .{ 'A', ' ', ' ', ' ' },
            .chain_id_len = 1,
            .seq_id = 1,
            .compound_id = .{ 'A', 'L', 'A', ' ' },
            .compound_id_len = 3,
            .residue_type = .ala,
            .secondary_structure = .alpha_helix,
            .complete = true,
            .phi = -57.0,
            .psi = -47.0,
        },
    };

    const result = DsspResult{
        .residues = &residues,
        .ss_bonds = &.{},
        .statistics = .{ .total_residues = 1, .complete_residues = 1 },
        .side_chain_storage = &.{},
        .near_pairs = &.{},
        .allocator = allocator,
    };

    var buf: std.ArrayListAligned(u8, null) = .empty;
    defer buf.deinit(allocator);

    try writeJson(buf.writer(allocator), &result);

    const output = buf.items;
    try std.testing.expect(std.mem.indexOf(u8, output, "\"chain_id\": \"A\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, output, "\"secondary_structure\": \"H\"") != null);
    try std.testing.expect(std.mem.indexOf(u8, output, "\"total_residues\": 1") != null);
}

test "writeLegacy - produces output" {
    const allocator = std.testing.allocator;

    var residues = [_]Residue{
        .{
            .chain_id = .{ 'A', ' ', ' ', ' ' },
            .chain_id_len = 1,
            .seq_id = 1,
            .compound_id = .{ 'A', 'L', 'A', ' ' },
            .compound_id_len = 3,
            .residue_type = .ala,
            .secondary_structure = .loop,
            .complete = true,
            .ca = types.Vec3f32{ .x = 1.5, .y = 2.0, .z = 3.0 },
        },
    };

    const result = DsspResult{
        .residues = &residues,
        .ss_bonds = &.{},
        .statistics = .{ .total_residues = 1, .complete_residues = 1 },
        .side_chain_storage = &.{},
        .near_pairs = &.{},
        .allocator = allocator,
    };

    var buf: std.ArrayListAligned(u8, null) = .empty;
    defer buf.deinit(allocator);

    try writeLegacy(buf.writer(allocator), &result);

    const output = buf.items;
    try std.testing.expect(std.mem.indexOf(u8, output, "RESIDUE") != null);
    try std.testing.expect(output.len > 100);
}
