"""dssp-zig: Python bindings for DSSP secondary structure assignment."""

from .dssp import calculate, calculate_from_file
from .types import Angles, DsspResult, HBond, Residue, Statistics

__version__ = "0.1.0"
__all__ = [
    "calculate",
    "calculate_from_file",
    "DsspResult",
    "Residue",
    "Statistics",
    "Angles",
    "HBond",
]
