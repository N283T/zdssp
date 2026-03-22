pub const types = @import("types.zig");
pub const geometry = @import("geometry.zig");
pub const residue = @import("residue.zig");
pub const json_parser = @import("json_parser.zig");
pub const mmcif_parser = @import("mmcif_parser.zig");
pub const pdb_parser = @import("pdb_parser.zig");
pub const cif = @import("cif.zig");
pub const hbond = @import("hbond.zig");
pub const beta_sheet = @import("beta_sheet.zig");
pub const helix = @import("helix.zig");
pub const dssp = @import("dssp.zig");
pub const accessibility = @import("accessibility.zig");
pub const json_writer = @import("json_writer.zig");
pub const neighbor_list = @import("neighbor_list.zig");
pub const simd = @import("simd.zig");
pub const thread_pool = @import("thread_pool.zig");
pub const batch = @import("batch.zig");
pub const gzip = @import("gzip.zig");
pub const log = @import("log.zig");
pub const cli = @import("cli.zig");
pub const mmcif_writer = @import("mmcif_writer.zig");

// Re-export primary types at package level
pub const Vec3 = types.Vec3;
pub const Vec3f32 = types.Vec3f32;
pub const StructureType = types.StructureType;
pub const HelixType = types.HelixType;
pub const ResidueType = types.ResidueType;
pub const Residue = residue.Residue;
pub const DsspResult = dssp.DsspResult;
pub const DsspConfig = dssp.DsspConfig;
pub const calculate = dssp.calculate;

test {
    _ = types;
    _ = geometry;
    _ = residue;
    _ = json_parser;
    _ = mmcif_parser;
    _ = pdb_parser;
    _ = cif;
    _ = hbond;
    _ = beta_sheet;
    _ = helix;
    _ = dssp;
    _ = accessibility;
    _ = json_writer;
    _ = neighbor_list;
    _ = simd;
    _ = thread_pool;
    _ = batch;
    _ = gzip;
    _ = log;
    _ = cli;
    _ = mmcif_writer;
}
