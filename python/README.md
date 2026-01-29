# dssp-zig Python Bindings

Python bindings for [dssp-zig](https://github.com/N283T/dssp-zig), a fast DSSP implementation in Zig.

## Installation

```bash
# Install the Python package
pip install -e python/

# Make sure dssp_zig binary is built and in PATH
zig build
export PATH="$PWD/zig-out/bin:$PATH"
```

## Usage

### From file

```python
from dssp_zig import calculate_from_file

result = calculate_from_file("structure.cif")

# Get secondary structure string
print(result.get_secondary_structure())  # e.g., "  HHHHH  EEEE  "

# Get sequence
print(result.get_sequence())  # e.g., "ACDEFGHIKLMNPQRSTVWY"

# Access individual residues
for residue in result.residues:
    print(f"{residue.chain_id}:{residue.seq_id} {residue.secondary_structure} {residue.accessibility:.1f}")
```

### From structure data

```python
from dssp_zig import calculate

# From string
with open("structure.pdb") as f:
    result = calculate(f.read(), format="pdb")

# From bytes
with open("structure.cif", "rb") as f:
    result = calculate(f.read(), format="cif")

# From file object
with open("structure.cif", "rb") as f:
    result = calculate(f, format="cif")
```

### Options

```python
result = calculate_from_file(
    "structure.cif",
    model=1,              # Model number (default: 1)
    no_accessibility=False,  # Skip accessibility calculation
    pp_stretch=3,         # PP-II helix stretch (2 or 3)
    n_threads=0,          # Thread count (0=auto, 1=single)
)
```

## Result Structure

```python
result.statistics.total_residues    # Total number of residues
result.statistics.complete_residues # Residues with all backbone atoms
result.statistics.hbond_count       # Number of hydrogen bonds
result.statistics.ss_bond_count     # Number of disulfide bonds

result.residues[0].chain_id         # Chain identifier
result.residues[0].seq_id           # Sequence number
result.residues[0].secondary_structure  # H, E, T, S, G, I, B, or space
result.residues[0].accessibility    # Surface accessibility (Å²)
result.residues[0].angles.phi       # Phi dihedral angle
result.residues[0].angles.psi       # Psi dihedral angle
```

## Secondary Structure Codes

| Code | Structure |
|------|-----------|
| H | Alpha helix |
| E | Extended strand (beta sheet) |
| G | 3-10 helix |
| I | Pi helix |
| T | Turn |
| S | Bend |
| B | Beta bridge |
| (space) | Loop/coil |

## Requirements

- Python 3.10+
- dssp_zig binary (built from the main project)
