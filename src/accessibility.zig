const std = @import("std");
const math = std.math;
const Allocator = std.mem.Allocator;
const types = @import("types.zig");
const residue_mod = @import("residue.zig");
const neighbor_list_mod = @import("neighbor_list.zig");

const Vec3f32 = types.Vec3f32;
const Residue = residue_mod.Residue;
const SideChainAtom = residue_mod.SideChainAtom;

// ---------------------------------------------------------------------------
// Fibonacci sphere surface dots (dssp.cpp:627-650)
// ---------------------------------------------------------------------------

const kN = types.kFibonacciN; // 200
const kPointCount = 2 * kN + 1; // 401

/// Pre-computed Fibonacci sphere points and per-point solid angle weight.
const SurfaceDots = struct {
    points: [kPointCount]Vec3f32,
    weight: f32,

    fn init() SurfaceDots {
        @setEvalBranchQuota(10000);
        const golden_ratio: f32 = (1.0 + @sqrt(@as(f32, 5.0))) / 2.0;
        const point_count_f: f32 = @floatFromInt(kPointCount);
        const w = 4.0 * math.pi / point_count_f;

        var dots = SurfaceDots{
            .points = undefined,
            .weight = w,
        };

        for (0..kPointCount) |idx| {
            const i_int: i32 = @as(i32, @intCast(idx)) - kN;
            const i: f32 = @floatFromInt(i_int);

            // Latitude
            const lat = math.asin(2.0 * i / point_count_f);

            // Longitude (golden spiral)
            const lon: f32 = @floatCast(@mod(@as(f64, @floatCast(i)), @as(f64, @floatCast(golden_ratio))) *
                2.0 * math.pi / @as(f64, @floatCast(golden_ratio)));

            dots.points[idx] = Vec3f32{
                .x = @sin(lon) * @cos(lat),
                .y = @cos(lon) * @cos(lat),
                .z = @sin(lat),
            };
        }

        return dots;
    }
};

const surface_dots = SurfaceDots.init();

// ---------------------------------------------------------------------------
// Neighbour atom record for surface calculation
// ---------------------------------------------------------------------------

const NeighbourAtom = struct {
    location: Vec3f32,
    radius_sq: f32, // (radius_atom + radius_water)^2
    distance: f32, // distance from reference atom
};

// ---------------------------------------------------------------------------
// Surface accessibility (dssp.cpp:610-714)
// ---------------------------------------------------------------------------

/// Calculate the accessible surface area for a single atom.
///
/// Uses Fibonacci sphere test points to determine which fraction
/// of the atom's surface is not occluded by neighbouring atoms.
fn calculateAtomSurface(
    atom_radius: f32,
    neighbours: []const NeighbourAtom,
) f32 {
    const radius = atom_radius + types.kRadiusWater;
    var surface: f32 = 0.0;

    for (surface_dots.points) |dot| {
        const test_point = dot.scale(radius);

        var free = true;
        for (neighbours) |nb| {
            const dx = test_point.x - nb.location.x;
            const dy = test_point.y - nb.location.y;
            const dz = test_point.z - nb.location.z;
            const dist_sq = dx * dx + dy * dy + dz * dz;
            if (dist_sq < nb.radius_sq) {
                free = false;
                break;
            }
        }

        if (free) {
            surface += surface_dots.weight;
        }
    }

    return surface * radius * radius;
}

/// Collect neighbouring atoms relative to a reference atom.
/// Returns atoms from nearby residues whose extended radius overlaps.
fn collectNeighbours(
    atom: Vec3f32,
    atom_radius: f32,
    residues: []const Residue,
    self_idx: usize,
    allocator: Allocator,
) ![]NeighbourAtom {
    var neighbours: std.ArrayListAligned(NeighbourAtom, null) = .empty;
    errdefer neighbours.deinit(allocator);

    const probe = atom_radius + types.kRadiusWater;

    for (residues, 0..) |res, i| {
        if (i == self_idx) continue;
        if (!res.complete) continue;

        // Quick bounding-box check using CA distance
        // Max atom radius ~2Å + water 1.4Å + probe ~3.3Å ≈ generous cutoff
        const ca_dist = atom.distance(res.ca);
        if (ca_dist > 12.0) continue;

        // Add backbone atoms
        try addNeighbour(&neighbours, allocator, atom, probe, res.n, types.kRadiusN);
        try addNeighbour(&neighbours, allocator, atom, probe, res.ca, types.kRadiusCA);
        try addNeighbour(&neighbours, allocator, atom, probe, res.c, types.kRadiusC);
        try addNeighbour(&neighbours, allocator, atom, probe, res.o, types.kRadiusO);

        // Add side chain atoms
        for (res.side_chain) |sc| {
            try addNeighbour(&neighbours, allocator, atom, probe, sc.pos, types.kRadiusSideAtom);
        }
    }

    // Sort by distance (nearest first for early exit optimisation)
    std.mem.sort(NeighbourAtom, neighbours.items, {}, struct {
        fn lessThan(_: void, a: NeighbourAtom, b: NeighbourAtom) bool {
            return a.distance < b.distance;
        }
    }.lessThan);

    return neighbours.toOwnedSlice(allocator);
}

fn addNeighbour(
    list: *std.ArrayListAligned(NeighbourAtom, null),
    allocator: Allocator,
    atom: Vec3f32,
    probe: f32,
    nb_pos: Vec3f32,
    nb_radius: f32,
) !void {
    const nb_extended = nb_radius + types.kRadiusWater;
    const dist = atom.distance(nb_pos);
    if (dist < probe + nb_extended) {
        // Store position relative to atom centre (so test points are also relative)
        try list.append(allocator, .{
            .location = nb_pos.sub(atom),
            .radius_sq = nb_extended * nb_extended,
            .distance = dist,
        });
    }
}

// ---------------------------------------------------------------------------
// Public API
// ---------------------------------------------------------------------------

/// Calculate surface accessibility for all residues.
///
/// Each residue's accessibility is the sum of per-atom accessible surface
/// areas (N, CA, C, O, plus side chain atoms).
pub fn calculateAccessibilities(residues: []Residue, allocator: Allocator) !void {
    for (residues, 0..) |*res, i| {
        if (!res.complete) continue;

        var total: f32 = 0.0;

        // Backbone atoms
        const backbone_atoms = [_]struct { pos: Vec3f32, radius: f32 }{
            .{ .pos = res.n, .radius = types.kRadiusN },
            .{ .pos = res.ca, .radius = types.kRadiusCA },
            .{ .pos = res.c, .radius = types.kRadiusC },
            .{ .pos = res.o, .radius = types.kRadiusO },
        };

        for (backbone_atoms) |ba| {
            const neighbours = try collectNeighbours(ba.pos, ba.radius, residues, i, allocator);
            defer allocator.free(neighbours);
            total += calculateAtomSurface(ba.radius, neighbours);
        }

        // Side chain atoms
        for (res.side_chain) |sc| {
            const neighbours = try collectNeighbours(sc.pos, types.kRadiusSideAtom, residues, i, allocator);
            defer allocator.free(neighbours);
            total += calculateAtomSurface(types.kRadiusSideAtom, neighbours);
        }

        res.accessibility = total;
    }
}

// ---------------------------------------------------------------------------
// Optimized accessibility using spatial hash grid
// ---------------------------------------------------------------------------

/// Collect neighbours using a pre-built residue neighbor list.
///
/// Instead of scanning all residues (O(N)), only checks residues that
/// are known to be nearby via the spatial hash grid (O(nearby)).
fn collectNeighboursFromList(
    atom: Vec3f32,
    atom_radius: f32,
    residues: []const Residue,
    self_idx: usize,
    residue_neighbors: []const u32,
    allocator: Allocator,
) ![]NeighbourAtom {
    var neighbours: std.ArrayListAligned(NeighbourAtom, null) = .empty;
    errdefer neighbours.deinit(allocator);

    const probe = atom_radius + types.kRadiusWater;

    for (residue_neighbors) |j| {
        if (j == self_idx) continue;
        const res = &residues[j];
        if (!res.complete) continue;

        // Add backbone atoms
        try addNeighbour(&neighbours, allocator, atom, probe, res.n, types.kRadiusN);
        try addNeighbour(&neighbours, allocator, atom, probe, res.ca, types.kRadiusCA);
        try addNeighbour(&neighbours, allocator, atom, probe, res.c, types.kRadiusC);
        try addNeighbour(&neighbours, allocator, atom, probe, res.o, types.kRadiusO);

        // Add side chain atoms
        for (res.side_chain) |sc| {
            try addNeighbour(&neighbours, allocator, atom, probe, sc.pos, types.kRadiusSideAtom);
        }
    }

    // Sort by distance (nearest first for early exit optimisation)
    std.mem.sort(NeighbourAtom, neighbours.items, {}, struct {
        fn lessThan(_: void, a: NeighbourAtom, b: NeighbourAtom) bool {
            return a.distance < b.distance;
        }
    }.lessThan);

    return neighbours.toOwnedSlice(allocator);
}

/// Calculate surface accessibility using a spatial hash grid for neighbor finding.
///
/// This is O(N + nearby) per residue instead of O(N²) total, providing
/// significant speedup for large proteins (>100 residues).
pub fn calculateAccessibilitiesOptimized(residues: []Residue, allocator: Allocator) !void {
    const n = residues.len;
    if (n == 0) return;

    // Extract CA positions and completeness flags
    const ca_positions = try allocator.alloc(Vec3f32, n);
    defer allocator.free(ca_positions);
    const complete = try allocator.alloc(bool, n);
    defer allocator.free(complete);

    for (residues, 0..) |res, i| {
        ca_positions[i] = res.ca;
        complete[i] = res.complete;
    }

    // Build residue-level neighbor list with 12 Å cutoff
    // (matches the CA distance check in the original collectNeighbours)
    const residue_neighbors = try neighbor_list_mod.buildResidueNeighborList(
        ca_positions,
        complete,
        12.0,
        allocator,
    );
    defer neighbor_list_mod.freeResidueNeighborList(residue_neighbors, allocator);

    // Calculate per-residue accessibility using the neighbor list
    for (residues, 0..) |*res, i| {
        if (!res.complete) continue;

        var total: f32 = 0.0;

        const backbone_atoms = [_]struct { pos: Vec3f32, radius: f32 }{
            .{ .pos = res.n, .radius = types.kRadiusN },
            .{ .pos = res.ca, .radius = types.kRadiusCA },
            .{ .pos = res.c, .radius = types.kRadiusC },
            .{ .pos = res.o, .radius = types.kRadiusO },
        };

        for (backbone_atoms) |ba| {
            const neighbours = try collectNeighboursFromList(
                ba.pos, ba.radius, residues, i, residue_neighbors[i], allocator,
            );
            defer allocator.free(neighbours);
            total += calculateAtomSurface(ba.radius, neighbours);
        }

        for (res.side_chain) |sc| {
            const neighbours = try collectNeighboursFromList(
                sc.pos, types.kRadiusSideAtom, residues, i, residue_neighbors[i], allocator,
            );
            defer allocator.free(neighbours);
            total += calculateAtomSurface(types.kRadiusSideAtom, neighbours);
        }

        res.accessibility = total;
    }
}

// ---------------------------------------------------------------------------
// Tests
// ---------------------------------------------------------------------------

test "SurfaceDots - correct count and unit sphere" {
    try std.testing.expectEqual(@as(usize, 401), surface_dots.points.len);

    // All points should be on unit sphere (length ≈ 1.0)
    for (surface_dots.points) |p| {
        try std.testing.expectApproxEqAbs(@as(f32, 1.0), p.length(), 0.01);
    }

    // Weight should be 4π/401 ≈ 0.0313
    try std.testing.expectApproxEqAbs(@as(f32, 4.0 * math.pi / 401.0), surface_dots.weight, 0.001);
}

test "calculateAtomSurface - isolated atom" {
    // An atom with no neighbours should have full surface area = 4πr²
    const radius: f32 = types.kRadiusCA; // 1.87
    const total_radius = radius + types.kRadiusWater; // 1.87 + 1.4 = 3.27
    const expected = 4.0 * math.pi * total_radius * total_radius;

    const neighbours = &[_]NeighbourAtom{};

    const result = calculateAtomSurface(radius, neighbours);
    // Should be approximately 4πr² (within ~1% due to finite point count)
    try std.testing.expectApproxEqRel(expected, result, 0.02);
}

test "calculateAccessibilities - single isolated residue" {
    const allocator = std.testing.allocator;

    var residues = [_]Residue{
        .{
            .n = Vec3f32{ .x = 0.0, .y = 0.0, .z = 0.0 },
            .ca = Vec3f32{ .x = 1.5, .y = 0.0, .z = 0.0 },
            .c = Vec3f32{ .x = 2.5, .y = 0.0, .z = 0.0 },
            .o = Vec3f32{ .x = 2.5, .y = 1.2, .z = 0.0 },
            .complete = true,
        },
    };

    try calculateAccessibilities(&residues, allocator);
    // Single residue should have non-zero accessibility
    try std.testing.expect(residues[0].accessibility > 0.0);
}
