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
/// Matches C++ DSSP output format from dssp-io.cpp.
pub fn writeLegacy(writer: anytype, result: *const DsspResult) !void {
    // Header line
    try writer.writeAll("  #  RESIDUE AA STRUCTURE BP1 BP2  ACC     N-H-->O    O-->H-N    N-H-->O    O-->H-N    TCO  KAPPA ALPHA  PHI   PSI    X-CA   Y-CA   Z-CA\n");

    for (result.residues, 0..) |res, i| {
        // Columns: nr (5), seq_num (5), ins_code (1), strand_id (1), space, code (1)
        // seq_id is signed but print without sign prefix (just like C++)
        const seq_id_unsigned: u32 = if (res.seq_id < 0) 0 else @intCast(res.seq_id);
        try writer.print("{:>5}{:>5} {s} ", .{ i + 1, seq_id_unsigned, res.getChainId() });

        // Residue type - cysteines with SS-bridges get lowercase letters
        const code: u8 = if (res.residue_type == .cys and res.ss_bridge_nr > 0)
            'a' + @as(u8, @intCast((res.ss_bridge_nr - 1) % 26))
        else
            res.residue_type.toChar();
        try writer.print("{c}  ", .{code});

        // SS type character
        try writer.print("{c}", .{res.secondary_structure.toChar()});

        // Helix flags in C++ order: PP (helix[3]), 3-10 (helix[0]), alpha (helix[1]), pi (helix[2])
        const helix_order = [_]struct { idx: usize, mid: u8 }{
            .{ .idx = 3, .mid = 'P' }, // PP-II
            .{ .idx = 0, .mid = '3' }, // 3-10 helix
            .{ .idx = 1, .mid = '4' }, // alpha helix
            .{ .idx = 2, .mid = '5' }, // pi helix
        };
        for (helix_order) |ht| {
            const flag = res.helix_flags[ht.idx];
            const c: u8 = switch (flag) {
                .none => ' ',
                .start => '>',
                .end => '<',
                .start_and_end => 'X',
                .middle => ht.mid,
            };
            try writer.print("{c}", .{c});
        }

        // Bend character
        const bend_c: u8 = if (res.bend) 'S' else ' ';
        try writer.print("{c}", .{bend_c});

        // Chirality character (from alpha angle sign)
        const chirality: u8 = if (res.alpha) |alpha| (if (alpha < 0) '-' else '+') else ' ';
        try writer.print("{c}", .{chirality});

        // Bridge labels
        for (res.beta_partner) |bp| {
            if (bp.residue_index != null and bp.ladder > 0) {
                const label: u8 = if (bp.parallel)
                    'a' + @as(u8, @intCast((bp.ladder - 1) % 26))
                else
                    'A' + @as(u8, @intCast((bp.ladder - 1) % 26));
                try writer.print("{c}", .{label});
            } else {
                try writer.writeAll(" ");
            }
        }

        // Bridge partners (BP1, BP2)
        for (res.beta_partner) |bp| {
            if (bp.residue_index) |idx| {
                try writer.print("{d:>4}", .{(idx + 1) % 10000});
            } else {
                try writer.writeAll("   0");
            }
        }

        // Sheet label
        const sheet_c: u8 = if (res.sheet > 0 and res.sheet <= 26)
            @as(u8, 'A') + @as(u8, @intCast((res.sheet - 1) % 26))
        else
            ' ';
        try writer.print("{c}", .{sheet_c});

        // Accessibility (rounded to integer, no sign)
        const acc_int: u32 = @intFromFloat(@floor(res.accessibility + 0.5));
        try writer.print("{:>4}", .{acc_int});

        // H-bonds in C++ order: NHO[0] (acceptor), ONH[0] (donor), NHO[1] (acceptor), ONH[1] (donor)
        // Each preceded by a space, then 11-char right-aligned string
        try writer.writeByte(' ');
        try writeHBondAcceptor(writer, res, 0, i);
        try writeHBondDonor(writer, res, 0, i);
        try writeHBondAcceptor(writer, res, 1, i);
        try writeHBondDonor(writer, res, 1, i);

        // Angles: TCO (3 decimals), kappa/alpha/phi/psi (1 decimal)
        try writeAngleLegacy(writer, res.tco, 3);
        try writeAngleLegacy(writer, res.kappa, 1);
        try writeAngleLegacy(writer, res.alpha, 1);
        try writeAngleLegacy(writer, res.phi, 1);
        try writeAngleLegacy(writer, res.psi, 1);

        // CA coordinates
        try writer.print(" {:>6.1} {:>6.1} {:>6.1}", .{ res.ca.x, res.ca.y, res.ca.z });
        try writer.writeAll("\n");
    }
}

/// Write N-H-->O bond (where this residue's NH donates to) in legacy format.
/// C++ format: {:>11s} containing "{:d},{:3.1f}" e.g. "    -4,-2.0"
fn writeHBondAcceptor(writer: anytype, res: Residue, slot: usize, self_idx: usize) !void {
    const hb = res.hbond_acceptor[slot];
    if (hb.residue_index) |idx| {
        const offset: i32 = @as(i32, @intCast(idx)) - @as(i32, @intCast(self_idx));
        // Format "{offset},{energy:.1}" then right-pad to 11 chars
        var buf: [16]u8 = undefined;
        const len = (std.fmt.bufPrint(&buf, "{d},{d:.1}", .{ offset, hb.energy }) catch unreachable).len;
        // Right-align in 11 chars
        const padding = 11 -| len;
        for (0..padding) |_| try writer.writeByte(' ');
        try writer.writeAll(buf[0..len]);
    } else {
        try writer.writeAll("     0, 0.0");
    }
}

/// Write O-->H-N bond (where this residue's CO accepts from) in legacy format.
fn writeHBondDonor(writer: anytype, res: Residue, slot: usize, self_idx: usize) !void {
    const hb = res.hbond_donor[slot];
    if (hb.residue_index) |idx| {
        const offset: i32 = @as(i32, @intCast(idx)) - @as(i32, @intCast(self_idx));
        var buf: [16]u8 = undefined;
        const len = (std.fmt.bufPrint(&buf, "{d},{d:.1}", .{ offset, hb.energy }) catch unreachable).len;
        const padding = 11 -| len;
        for (0..padding) |_| try writer.writeByte(' ');
        try writer.writeAll(buf[0..len]);
    } else {
        try writer.writeAll("     0, 0.0");
    }
}

fn writeAngleLegacy(writer: anytype, value: ?f32, precision: usize) !void {
    if (value) |v| {
        switch (precision) {
            3 => try writer.print("  {:>6.3}", .{v}),
            else => try writer.print("{:>6.1}", .{v}),
        }
    } else {
        // C++ uses 0.0 for undefined TCO (precision=3), 360.0 for other angles
        if (precision == 3) {
            try writer.writeAll("   0.000");
        } else {
            try writer.writeAll(" 360.0");
        }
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
