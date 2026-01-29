"""dssp-zig: Python bindings for DSSP secondary structure assignment."""

from .dssp import calculate, calculate_batch, calculate_from_file
from .types import (
    Angles,
    BatchResult,
    DsspResult,
    FileResult,
    HBond,
    Residue,
    Statistics,
)

__version__ = "0.1.0"
__all__ = [
    "calculate",
    "calculate_batch",
    "calculate_from_file",
    "BatchResult",
    "DsspResult",
    "FileResult",
    "Residue",
    "Statistics",
    "Angles",
    "HBond",
]
