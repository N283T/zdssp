"""CLI wrapper for dssp-zig."""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import BinaryIO

from .types import DsspResult


def _find_executable() -> str:
    """Find the dssp_zig executable."""
    # Check if in PATH
    exe = shutil.which("dssp_zig")
    if exe:
        return exe

    # Check common locations relative to this package
    package_dir = Path(__file__).parent
    candidates = [
        package_dir / "bin" / "dssp_zig",  # Bundled binary
        package_dir.parent.parent / "zig-out" / "bin" / "dssp_zig",  # Dev build
    ]

    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return str(candidate)

    raise FileNotFoundError(
        "dssp_zig executable not found. "
        "Please ensure it is installed and in your PATH, "
        "or build it with 'zig build' in the dssp-zig directory."
    )


def calculate_from_file(
    path: str | Path,
    *,
    model: int | None = None,
    no_accessibility: bool = False,
    pp_stretch: int | None = None,
    n_threads: int | None = None,
    executable: str | None = None,
) -> DsspResult:
    """
    Calculate DSSP for a structure file.

    Args:
        path: Path to PDB or mmCIF file.
        model: Model number to process (default: 1).
        no_accessibility: Skip accessibility calculation.
        pp_stretch: PP-II helix stretch length (2 or 3, default: 3).
        n_threads: Number of threads (0=auto, 1=single, default: 0).
        executable: Path to dssp_zig executable (auto-detected if None).

    Returns:
        DsspResult with secondary structure assignments.

    Raises:
        FileNotFoundError: If input file or executable not found.
        RuntimeError: If DSSP calculation fails.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Input file not found: {path}")

    exe = executable or _find_executable()

    cmd = [exe, str(path), "--format", "json"]

    if model is not None:
        cmd.extend(["--model", str(model)])
    if no_accessibility:
        cmd.append("--no-accessibility")
    if pp_stretch is not None:
        cmd.extend(["--pp-stretch", str(pp_stretch)])
    if n_threads is not None:
        cmd.extend(["--n-threads", str(n_threads)])

    result = subprocess.run(cmd, capture_output=True, text=True, check=False)

    if result.returncode != 0:
        raise RuntimeError(f"DSSP calculation failed: {result.stderr}")

    data = json.loads(result.stdout)
    return DsspResult.from_dict(data)


def calculate(
    structure: str | bytes | BinaryIO,
    format: str = "pdb",  # noqa: A002
    *,
    model: int | None = None,
    no_accessibility: bool = False,
    pp_stretch: int | None = None,
    n_threads: int | None = None,
    executable: str | None = None,
) -> DsspResult:
    """
    Calculate DSSP for structure data.

    Args:
        structure: Structure data as string, bytes, or file-like object.
        format: Input format ('pdb', 'cif', or 'mmcif').
        model: Model number to process (default: 1).
        no_accessibility: Skip accessibility calculation.
        pp_stretch: PP-II helix stretch length (2 or 3, default: 3).
        n_threads: Number of threads (0=auto, 1=single, default: 0).
        executable: Path to dssp_zig executable (auto-detected if None).

    Returns:
        DsspResult with secondary structure assignments.

    Raises:
        ValueError: If format is invalid.
        RuntimeError: If DSSP calculation fails.
    """
    # Normalize format
    format_lower = format.lower()
    if format_lower in ("cif", "mmcif"):
        suffix = ".cif"
    elif format_lower == "pdb":
        suffix = ".pdb"
    else:
        raise ValueError(f"Unsupported format: {format}. Use 'pdb', 'cif', or 'mmcif'.")

    # Get structure data
    if isinstance(structure, str):
        data = structure.encode("utf-8")
    elif isinstance(structure, bytes):
        data = structure
    else:
        data = structure.read()
        if isinstance(data, str):
            data = data.encode("utf-8")

    # Write to temp file and calculate
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=True) as tmp:
        tmp.write(data)
        tmp.flush()

        return calculate_from_file(
            tmp.name,
            model=model,
            no_accessibility=no_accessibility,
            pp_stretch=pp_stretch,
            n_threads=n_threads,
            executable=executable,
        )
