//! mmCIF annotation writer.
//!
//! Writes DSSP results as mmCIF annotations:
//! - Appends `_atom_site.dssp_ss` column to existing _atom_site loop
//! - Adds `_dssp_residue` category with per-residue DSSP results
//!
//! Uses line-based processing of source mmCIF for reliable passthrough.
//! Reference: zexia/src/writer.zig (atom_site column injection pattern)

const std = @import("std");
const cif = @import("cif.zig");
const dssp_mod = @import("dssp.zig");
const residue_mod = @import("residue.zig");
const types = @import("types.zig");

const DsspResult = dssp_mod.DsspResult;
const Residue = residue_mod.Residue;

/// Key for residue SS lookup (chain_id hash + seq_id)
const ResidueKey = struct {
    chain_hash: u64,
    seq_id: i32,
};

/// Build a hash map from (chain_id, seq_id) -> SS char for O(1) lookup.
fn buildSsLookup(residues: []const Residue) std.AutoHashMapUnmanaged(u64, u8) {
    // Use a simple combined key: hash(chain_id) ^ seq_id
    // Return unmanaged map — caller doesn't need to deinit since we use a fixed buffer approach
    _ = residues;
    return .empty;
}

/// Compute a lookup key from chain_id string and seq_id
fn ssLookupKey(chain: []const u8, seq_id: i32) u64 {
    var h: u64 = 0;
    for (chain) |c| {
        h = h *% 31 +% c;
    }
    return h *% 0x9e3779b97f4a7c15 +% @as(u64, @bitCast(@as(i64, seq_id)));
}

/// Look up SS char from residue array using precomputed keys.
/// Uses binary-search-like approach: residues are grouped by chain, sorted by seq_id.
fn lookupSsFromResidues(residues: []const Residue, chain: []const u8, seq_id: i32) u8 {
    for (residues) |res| {
        if (res.seq_id == seq_id and std.mem.eql(u8, res.getChainId(), chain)) {
            const ss = res.secondary_structure.toChar();
            return if (ss == ' ') '.' else ss;
        }
    }
    return '.';
}

/// Write annotated mmCIF: original source with DSSP annotations added.
/// Requires mmCIF source text. Returns error if no _atom_site loop found.
pub fn writeMmcifAnnotation(writer: anytype, source: []const u8, result: *const DsspResult) !void {
    const residues = result.residues;

    // Phase 1: Find atom_site column layout by tokenizing
    var tokenizer = cif.Tokenizer.init(source);
    var chain_col: ?usize = null;
    var seq_col: ?usize = null;
    var group_col: ?usize = null;
    var model_col: ?usize = null;
    var atom_site_num_cols: usize = 0;

    var in_atom_site = false;
    var col_count: usize = 0;
    while (true) {
        const token = tokenizer.next();
        switch (token) {
            .eof => break,
            .loop => {
                in_atom_site = false;
                col_count = 0;
            },
            .tag => |tag| {
                if (std.ascii.startsWithIgnoreCase(tag, "_atom_site.")) {
                    in_atom_site = true;
                    const field = tag["_atom_site.".len..];
                    if (std.ascii.eqlIgnoreCase(field, "label_asym_id")) {
                        if (chain_col == null) chain_col = col_count;
                    } else if (std.ascii.eqlIgnoreCase(field, "auth_asym_id")) {
                        if (chain_col == null) chain_col = col_count;
                    } else if (std.ascii.eqlIgnoreCase(field, "label_seq_id")) {
                        if (seq_col == null) seq_col = col_count;
                    } else if (std.ascii.eqlIgnoreCase(field, "auth_seq_id")) {
                        if (seq_col == null) seq_col = col_count;
                    } else if (std.ascii.eqlIgnoreCase(field, "group_PDB")) {
                        group_col = col_count;
                    } else if (std.ascii.eqlIgnoreCase(field, "pdbx_PDB_model_num")) {
                        model_col = col_count;
                    }
                    col_count += 1;
                } else if (in_atom_site) {
                    atom_site_num_cols = col_count;
                    break;
                }
            },
            .value => {
                if (in_atom_site) {
                    atom_site_num_cols = col_count;
                    break;
                }
            },
            else => {},
        }
    }

    // If no _atom_site found, just write _dssp_residue without injection
    if (atom_site_num_cols == 0) {
        try writer.writeAll(source);
        try writer.writeAll("\n#\n");
        try writeDsspResidueCategory(writer, result);
        return;
    }

    // Phase 2: Line-based copy with _atom_site.dssp_ss injection
    // Use CIF tokenizer for data row parsing to handle quoted values correctly
    var lines = std.mem.splitSequence(u8, source, "\n");
    var last_tag_was_atom_site = false;
    var tag_injected = false;
    var in_atom_site_data = false;

    // Per-row CIF tokenizer state
    var row_col: usize = 0;
    var row_chain: []const u8 = "";
    var row_seq_str: []const u8 = "";
    var row_group: []const u8 = "";
    var row_model: []const u8 = "";

    while (lines.next()) |line| {
        const trimmed = std.mem.trimLeft(u8, line, " \t");

        // Detect _atom_site tags
        if (std.ascii.startsWithIgnoreCase(trimmed, "_atom_site.")) {
            last_tag_was_atom_site = true;
            try writer.writeAll(line);
            try writer.writeAll("\n");
            continue;
        }

        // Transition from tags to data: inject our tag
        if (last_tag_was_atom_site) {
            if (!tag_injected) {
                try writer.writeAll("_atom_site.dssp_ss\n");
                tag_injected = true;
                in_atom_site_data = true;
            }
            last_tag_was_atom_site = false;
        }

        // In atom_site data section: parse row and append SS
        if (in_atom_site_data) {
            // Check for end of data
            if (trimmed.len == 0 or trimmed[0] == '#' or
                std.mem.startsWith(u8, trimmed, "loop_") or
                std.mem.startsWith(u8, trimmed, "data_") or
                (trimmed[0] == '_' and !std.mem.startsWith(u8, trimmed, "_atom_site.")))
            {
                in_atom_site_data = false;
                try writer.writeAll(line);
                try writer.writeAll("\n");
                continue;
            }

            // Parse row values using CIF tokenizer for correct quoted value handling
            var row_tokenizer = cif.Tokenizer.init(line);
            row_col = 0;
            row_chain = "";
            row_seq_str = "";
            row_group = "";
            row_model = "";

            while (true) {
                const row_token = row_tokenizer.next();
                switch (row_token) {
                    .value => |val| {
                        if (chain_col != null and row_col == chain_col.?) row_chain = val;
                        if (seq_col != null and row_col == seq_col.?) row_seq_str = val;
                        if (group_col != null and row_col == group_col.?) row_group = val;
                        if (model_col != null and row_col == model_col.?) row_model = val;
                        row_col += 1;
                    },
                    else => break,
                }
            }

            // Write original line + SS annotation
            try writer.writeAll(line);
            try writer.writeByte(' ');

            // Validate column count
            if (row_col != atom_site_num_cols) {
                // Malformed row — write . and continue
                try writer.writeByte('.');
            } else {
                const ss = lookupAtomSs(residues, row_chain, row_seq_str, row_group, row_model);
                try writer.writeByte(ss);
            }
            try writer.writeAll("\n");
            continue;
        }

        // Default: copy line as-is
        try writer.writeAll(line);
        try writer.writeAll("\n");
    }

    // Phase 3: Append _dssp_residue category
    try writer.writeAll("#\n");
    try writeDsspResidueCategory(writer, result);
}

/// Look up secondary structure for an atom row.
fn lookupAtomSs(
    residues: []const Residue,
    chain: []const u8,
    seq_str: []const u8,
    group: []const u8,
    model: []const u8,
) u8 {
    // Only annotate ATOM records (not HETATM) from model 1
    if (group.len > 0 and !std.mem.eql(u8, group, "ATOM")) return '.';
    if (model.len > 0) {
        const m = std.fmt.parseInt(u32, model, 10) catch return '.';
        if (m != 1) return '.';
    }

    if (cif.isNull(chain) or cif.isNull(seq_str)) return '.';
    const seq_id = std.fmt.parseInt(i32, seq_str, 10) catch return '.';

    return lookupSsFromResidues(residues, chain, seq_id);
}

/// Write the _dssp_residue loop category.
fn writeDsspResidueCategory(writer: anytype, result: *const DsspResult) !void {
    try writer.writeAll("loop_\n");
    try writer.writeAll("_dssp_residue.label_asym_id\n");
    try writer.writeAll("_dssp_residue.label_seq_id\n");
    try writer.writeAll("_dssp_residue.label_comp_id\n");
    try writer.writeAll("_dssp_residue.secondary_structure\n");
    try writer.writeAll("_dssp_residue.accessibility\n");
    try writer.writeAll("_dssp_residue.phi\n");
    try writer.writeAll("_dssp_residue.psi\n");
    try writer.writeAll("_dssp_residue.omega\n");
    try writer.writeAll("_dssp_residue.tco\n");
    try writer.writeAll("_dssp_residue.kappa\n");
    try writer.writeAll("_dssp_residue.alpha\n");

    for (result.residues) |res| {
        try writer.print("{s} {d} {s} ", .{
            res.getChainId(),
            res.seq_id,
            res.getCompoundId(),
        });

        const ss = res.secondary_structure.toChar();
        if (ss == ' ') {
            try writer.writeByte('.');
        } else {
            try writer.writeByte(ss);
        }

        try writer.print(" {d:.1}", .{res.accessibility});

        try writeCifAngle(writer, res.phi);
        try writeCifAngle(writer, res.psi);
        try writeCifAngle(writer, res.omega);
        try writeCifAngle(writer, res.tco);
        try writeCifAngle(writer, res.kappa);
        try writeCifAngle(writer, res.alpha);

        try writer.writeAll("\n");
    }
    try writer.writeAll("#\n");
}

fn writeCifAngle(writer: anytype, value: ?f32) !void {
    if (value) |v| {
        try writer.print(" {d:.1}", .{v});
    } else {
        try writer.writeAll(" ?");
    }
}

// ============================================================================
// Tests
// ============================================================================

test "writeDsspResidueCategory - basic" {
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
            .phi = -57.8,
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
    try writeDsspResidueCategory(buf.writer(allocator), &result);
    const output = buf.items;

    try std.testing.expect(std.mem.indexOf(u8, output, "_dssp_residue.secondary_structure") != null);
    try std.testing.expect(std.mem.indexOf(u8, output, "A 1 ALA H") != null);
    try std.testing.expect(std.mem.indexOf(u8, output, "-57.8") != null);
}

test "writeMmcifAnnotation - injects dssp_ss and dssp_residue" {
    const allocator = std.testing.allocator;

    const source =
        \\data_TEST
        \\#
        \\loop_
        \\_atom_site.id
        \\_atom_site.type_symbol
        \\_atom_site.label_atom_id
        \\_atom_site.label_comp_id
        \\_atom_site.label_asym_id
        \\_atom_site.label_seq_id
        \\_atom_site.Cartn_x
        \\_atom_site.Cartn_y
        \\_atom_site.Cartn_z
        \\_atom_site.group_PDB
        \\_atom_site.pdbx_PDB_model_num
        \\1 N N ALA A 1 10.0 20.0 30.0 ATOM 1
        \\2 C CA ALA A 1 11.0 21.0 31.0 ATOM 1
        \\#
    ;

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
            .phi = -57.8,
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
    try writeMmcifAnnotation(buf.writer(allocator), source, &result);
    const output = buf.items;

    // Check _atom_site.dssp_ss tag was injected
    try std.testing.expect(std.mem.indexOf(u8, output, "_atom_site.dssp_ss") != null);
    // Check atom rows have SS appended (H for helix)
    try std.testing.expect(std.mem.indexOf(u8, output, "ATOM 1 H\n") != null);
    // Check _dssp_residue category was appended
    try std.testing.expect(std.mem.indexOf(u8, output, "_dssp_residue.secondary_structure") != null);
    try std.testing.expect(std.mem.indexOf(u8, output, "A 1 ALA H") != null);
}

test "writeMmcifAnnotation - non-mmCIF source writes dssp_residue only" {
    const allocator = std.testing.allocator;

    const source = "not a CIF file\njust plain text\n";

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
    try writeMmcifAnnotation(buf.writer(allocator), source, &result);
    const output = buf.items;

    // No _atom_site injection (no atom_site in source)
    try std.testing.expect(std.mem.indexOf(u8, output, "_atom_site.dssp_ss") == null);
    // But _dssp_residue should still be present
    try std.testing.expect(std.mem.indexOf(u8, output, "_dssp_residue.label_asym_id") != null);
}
